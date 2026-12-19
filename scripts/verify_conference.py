#!/usr/bin/env python3
"""Verify a published conference: every referenced asset exists, media meets the size budget.

Usage:
    python3 scripts/verify_conference.py iclr2027 --expect 50 --dist web/dist

Checks `conference.json` against `web/public` (and optionally a built `web/dist`):
paper and bucket counts, one non-empty MP4 / captions / poster per paper, every
figure, 720p H.264 + AAC video, per-file and total size limits, and sessions
that cover each paper exactly once.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MB = 1024 * 1024


def probe(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def tree_size(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("conference", help="conference id, for example iclr2027")
    parser.add_argument("--expect", type=int, help="expected number of papers")
    parser.add_argument("--dist", type=Path, help="also check a built site, for example web/dist")
    parser.add_argument("--max-file-mb", type=float, default=50.0)
    parser.add_argument("--max-public-mb", type=float, default=400.0)
    parser.add_argument("--max-video-mb", type=float, default=5.0, help="soft budget per talk MP4")
    parser.add_argument("--video-size", default="1280x720")
    args = parser.parse_args()

    public = ROOT / "web" / "public" / "conferences"
    base = public / args.conference
    manifest = json.loads((base / "conference.json").read_text())
    papers = manifest["papers"]
    errors: list[str] = []
    warnings: list[str] = []

    if args.expect is not None and len(papers) != args.expect:
        errors.append(f"expected {args.expect} papers, found {len(papers)}")
    if manifest.get("paper_count") != len(papers):
        errors.append(f"paper_count {manifest.get('paper_count')} != {len(papers)} papers")
    ids = [paper["id"] for paper in papers]
    if len(ids) != len(set(ids)):
        errors.append("duplicate paper ids")

    index = json.loads((public / "index.json").read_text())
    entry = next((item for item in index["conferences"] if item["id"] == args.conference), None)
    if not entry:
        errors.append("conference missing from conferences/index.json")
    elif entry.get("paper_count") != len(papers):
        errors.append(f"index.json paper_count {entry.get('paper_count')} != {len(papers)}")

    buckets = Counter(paper.get("selection_bucket") or "" for paper in papers)
    for bucket in manifest.get("selection", {}).get("buckets", []):
        if buckets[bucket["id"]] != bucket["k"]:
            errors.append(f"bucket {bucket['id']}: {buckets[bucket['id']]} papers, wanted {bucket['k']}")
        ranks = sorted(p["selection_rank"] for p in papers if p.get("selection_bucket") == bucket["id"])
        if ranks != list(range(1, bucket["k"] + 1)):
            errors.append(f"bucket {bucket['id']}: selection_rank is not 1..{bucket['k']}")

    roots = [("public", base)]
    if args.dist:
        roots.append(("dist", ROOT / args.dist / "conferences" / args.conference))

    counts: Counter = Counter()
    video_total = 0
    for paper in papers:
        for label, root in roots:
            for kind in ("video", "captions", "poster"):
                target = root / paper[kind]
                if not target.is_file() or target.stat().st_size == 0:
                    errors.append(f"{label}: {paper['id']} missing or empty {kind}: {paper[kind]}")
                else:
                    counts[f"{label}:{kind}"] += 1
            for figure in paper.get("figures") or []:
                target = root / figure["src"]
                if not target.is_file() or target.stat().st_size == 0:
                    errors.append(f"{label}: {paper['id']} missing or empty figure {figure['src']}")
                else:
                    counts[f"{label}:figures"] += 1
        video = base / paper["video"]
        if not video.is_file():
            continue
        size = video.stat().st_size
        video_total += size
        if size > args.max_file_mb * MB:
            errors.append(f"{paper['id']}: talk.mp4 is {size / MB:.1f} MB")
        elif size > args.max_video_mb * MB:
            warnings.append(f"{paper['id']}: talk.mp4 is {size / MB:.1f} MB")
        info = probe(video)
        streams = {s["codec_type"]: s for s in info["streams"]}
        if "video" not in streams or "audio" not in streams:
            errors.append(f"{paper['id']}: streams {sorted(streams)}")
            continue
        found = f"{streams['video']['width']}x{streams['video']['height']}"
        if found != args.video_size or streams["video"]["codec_name"] != "h264" or streams["audio"]["codec_name"] != "aac":
            errors.append(f"{paper['id']}: {found} {streams['video']['codec_name']}/{streams['audio']['codec_name']}")
        duration = float(info["format"]["duration"])
        if not 60 <= duration <= 420:
            errors.append(f"{paper['id']}: duration {duration:.0f}s outside 60-420s")

    covered = Counter(pid for session in manifest["sessions"] for pid in session["paper_ids"])
    if set(covered) != set(ids) or any(count != 1 for count in covered.values()):
        errors.append("sessions do not cover every paper exactly once")

    biggest = max((f for f in (ROOT / "web" / "public").rglob("*") if f.is_file()), key=lambda f: f.stat().st_size)
    if biggest.stat().st_size > args.max_file_mb * MB:
        errors.append(f"{biggest.relative_to(ROOT)} is {biggest.stat().st_size / MB:.1f} MB")
    public_size = tree_size(ROOT / "web" / "public")
    if public_size > args.max_public_mb * MB:
        errors.append(f"web/public is {public_size / MB:.0f} MB (limit {args.max_public_mb:.0f})")

    print(f"{manifest['conference']['name']}: {len(papers)} papers, {len(manifest['sessions'])} sessions")
    for bucket in manifest.get("selection", {}).get("buckets", []):
        print(
            f"  {bucket['label']}: {bucket['count']} papers, mean {bucket['mean_score_min']}-{bucket['mean_score_max']}, "
            f"review scores {bucket['review_score_min']}-{bucket['review_score_max']}"
        )
    print(f"  assets checked: {dict(counts)}")
    print(
        f"  MP4 total {video_total / MB:.1f} MB (avg {video_total / MB / max(len(papers), 1):.2f} MB), "
        f"largest file {biggest.stat().st_size / MB:.1f} MB ({biggest.name}), web/public {public_size / MB:.1f} MB"
    )
    for warning in warnings:
        print(f"WARN {warning}")
    if errors:
        print("\n".join(f"ERROR {error}" for error in errors))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
