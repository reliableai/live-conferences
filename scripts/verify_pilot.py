#!/usr/bin/env python3
"""Check that the published pilot talks have video, audio, and captions."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "web" / "public" / "conferences" / "iclr2027" / "conference.json"


def probe(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def main() -> int:
    manifest = json.loads(MANIFEST.read_text())
    papers = manifest["papers"]
    if len(papers) < 5:
        print(f"Expected at least 5 pilot papers, found {len(papers)}")
        return 1
    errors = []
    for paper in papers:
        video = MANIFEST.parent / paper["video"]
        captions = MANIFEST.parent / paper["captions"]
        if not video.exists() or not captions.exists():
            errors.append(f"{paper['id']}: missing video or captions")
            continue
        info = probe(video)
        kinds = {stream["codec_type"] for stream in info.get("streams", [])}
        duration = float(info["format"]["duration"])
        if "video" not in kinds or "audio" not in kinds:
            errors.append(f"{paper['id']}: streams={sorted(kinds)}")
        if duration < 60:
            errors.append(f"{paper['id']}: duration {duration:.1f}s is too short")
        print(f"OK  {duration:6.1f}s  {paper['mean_score']:.2f}  {paper['title']}")
    if errors:
        print("\n".join(errors))
        return 1
    print(f"Verified {len(papers)} talks across {len(manifest['sessions'])} sessions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
