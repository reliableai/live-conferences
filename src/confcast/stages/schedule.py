from __future__ import annotations

import math
import re
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from confcast.config import ConferenceConfig
from confcast.io_utils import ensure_dir, read_json, write_json
from confcast.selection import BucketSpec, summarize_buckets


def run_schedule(config: ConferenceConfig) -> dict[str, Any]:
    papers = read_json(config.work_dir / "selected_papers.json", [])
    if not papers:
        raise SystemExit("No selected papers found. Run `confcast fetch` first.")

    enriched = []
    for paper in papers:
        paper_dir = config.work_dir / "papers" / paper["id"]
        talk = read_json(paper_dir / "talk.json", {})
        script = read_json(paper_dir / "script.json", {})
        extracted = read_json(paper_dir / "extract.json", {})
        if not talk:
            raise SystemExit(f"Missing rendered talk for {paper['id']}. Run `confcast render` first.")
        item = dict(paper)
        item["authors"] = extracted.get("authors") or paper.get("authors") or []
        item["duration_sec"] = talk.get("duration_sec")
        item["transcript"] = talk.get("transcript") or script.get("narration") or ""
        item["slides"] = script.get("slides") or []
        item["timeline"] = [
            {
                "start": entry.get("start"),
                "end": entry.get("end"),
                "heading": entry.get("heading"),
                "narration": entry.get("narration"),
            }
            for entry in talk.get("timeline") or []
        ]
        item["figures"] = extracted.get("figures") or []
        enriched.append(item)

    sessions = cluster_sessions(enriched, config)
    manifest = {
        "conference": {
            "id": config.id,
            "name": config.name,
            "short_name": config.short_name,
            "year": config.year,
            "tagline": config.tagline,
            "location": config.location,
            "dates": config.dates,
            "website": config.website,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "paper_count": len(enriched),
        "selection": {
            "limit": config.limit,
            "criterion": _selection_criterion(enriched, config.selection_specs),
            "source": config.source,
            "buckets": summarize_buckets(enriched, config.selection_specs),
        },
        "sessions": sessions,
        "papers": [_public_paper(config, paper) for paper in enriched],
    }
    write_json(config.work_dir / "conference.json", manifest)
    publish_web(config, manifest, enriched)
    print(f"Scheduled {len(enriched)} papers into {len(sessions)} sessions", flush=True)
    return manifest


def cluster_sessions(papers: list[dict[str, Any]], config: ConferenceConfig) -> list[dict[str, Any]]:
    """Group papers into topical sessions of roughly `papers_per_session` talks.

    Each primary area becomes a session when it is big enough. Large areas are
    split into balanced parts, and small areas are pooled into mixed sessions so
    no session is a lone talk. Papers inside a session keep program order.
    """
    # Small pilots should still feel like a program, not one lonely bucket.
    if len(papers) <= 12:
        return _cluster_small_run(papers, config)

    target = max(2, config.papers_per_session)
    min_size = max(3, target // 2)
    max_size = target + max(1, target // 3)

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for paper in papers:
        groups[_area_label(paper.get("primary_area") or "General")].append(paper)

    parts: list[tuple[str, list[dict[str, Any]], str]] = []
    pool: list[tuple[str, list[dict[str, Any]]]] = []
    for label, group in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        group = sorted(group, key=_program_order)
        if len(group) > max_size:
            chunks = math.ceil(len(group) / target)
            size, extra = divmod(len(group), chunks)
            cursor = 0
            for index in range(chunks):
                take = size + (1 if index < extra else 0)
                title = f"{label} ({index + 1} of {chunks})"
                parts.append((label, group[cursor:cursor + take], title))
                cursor += take
        elif len(group) >= min_size:
            parts.append((label, group, label))
        else:
            pool.append((label, group))

    mixed: list[list[tuple[str, list[dict[str, Any]]]]] = []
    current: list[tuple[str, list[dict[str, Any]]]] = []
    count = 0
    for label, group in pool:
        current.append((label, group))
        count += len(group)
        if count >= min_size:
            mixed.append(current)
            current, count = [], 0
    if current:
        if mixed:
            mixed[-1].extend(current)
        elif parts:
            label, group, title = min(parts, key=lambda part: len(part[1]))
            parts.remove((label, group, title))
            current.append((label, group))
            mixed.append(current)
        else:
            mixed.append(current)

    for members in mixed:
        merged = sorted((paper for _, group in members for paper in group), key=_program_order)
        dominant = max(members, key=lambda item: len(item[1]))
        if len(dominant[1]) * 2 >= len(merged):
            title = f"{dominant[0]} & related topics"
        else:
            title = f"Mixed topics: {dominant[0]} and more"
        parts.append((dominant[0], merged, title))

    parts.sort(key=lambda part: _program_order(part[1][0]))
    sessions = []
    for index, (label, group, title) in enumerate(parts, start=1):
        session = _session_from_papers(index, group)
        session["title"] = title
        session["track"] = label
        session["areas"] = sorted({_area_label(paper.get("primary_area") or "General") for paper in group})
        sessions.append(session)
    return sessions


def _program_order(paper: dict[str, Any]) -> tuple[int, str]:
    return (paper.get("rank") or 10**6, paper.get("id") or "")


def publish_web(config: ConferenceConfig, manifest: dict[str, Any], papers: list[dict[str, Any]]) -> None:
    web_dir = ensure_dir(config.web_dir)
    for paper in papers:
        src = config.work_dir / "papers" / paper["id"]
        dest = ensure_dir(web_dir / "papers" / paper["id"])
        for name in ("talk.mp4", "captions.vtt", "poster.png"):
            if (src / name).exists():
                shutil.copy2(src / name, dest / name)
        fig_src = src / "figures"
        fig_dest = ensure_dir(dest / "figures")
        if fig_src.exists():
            for figure in fig_src.glob("*.png"):
                shutil.copy2(figure, fig_dest / figure.name)
    write_json(web_dir / "conference.json", manifest)
    buckets = (manifest.get("selection") or {}).get("buckets") or []
    selection_label = " + ".join(f"{item['count']} {item['id']}" for item in buckets if item.get("count"))
    _update_index(config, manifest.get("paper_count") or len(papers), selection_label)


def _public_paper(config: ConferenceConfig, paper: dict[str, Any]) -> dict[str, Any]:
    paper_id = paper["id"]
    figures = []
    for figure in paper.get("figures") or []:
        figures.append(
            {
                "id": figure.get("id"),
                "caption": figure.get("caption"),
                "src": f"papers/{paper_id}/figures/{Path(figure.get('path', '')).name}",
            }
        )
    return {
        "id": paper_id,
        "rank": paper.get("rank"),
        "title": paper.get("title"),
        "authors": paper.get("authors") or [],
        "abstract": paper.get("abstract") or "",
        "primary_area": paper.get("primary_area") or "",
        "keywords": paper.get("keywords") or [],
        "score": paper.get("score", paper.get("mean_score")),
        "mean_score": paper.get("score", paper.get("mean_score")),
        "score_label": paper.get("score_label") or "score",
        "score_scale_max": paper.get("score_scale_max") or 4,
        "ratings": (paper.get("extra") or {}).get("ratings") or paper.get("ratings") or [],
        "review_scores": paper.get("review_scores") or (paper.get("extra") or {}).get("ratings") or [],
        "score_mean": paper.get("score_mean", paper.get("score", paper.get("mean_score"))),
        "score_min": paper.get("score_min"),
        "score_max": paper.get("score_max"),
        "score_std": paper.get("score_std"),
        "score_spread": paper.get("score_spread"),
        "selection_bucket": paper.get("selection_bucket") or "",
        "selection_label": paper.get("selection_label") or "",
        "selection_rank": paper.get("selection_rank"),
        "decision": paper.get("decision"),
        "landing_url": paper.get("landing_url") or paper.get("forum_url"),
        "forum_url": paper.get("landing_url") or paper.get("forum_url"),
        "pdf_url": paper.get("pdf_url"),
        "duration_sec": paper.get("duration_sec"),
        "video": f"papers/{paper_id}/talk.mp4",
        "captions": f"papers/{paper_id}/captions.vtt",
        "poster": f"papers/{paper_id}/poster.png",
        "transcript": paper.get("transcript") or "",
        "slides": paper.get("slides") or [],
        "timeline": paper.get("timeline") or [],
        "figures": figures,
    }


def _cluster_small_run(papers: list[dict[str, Any]], config: ConferenceConfig) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for paper in papers:
        groups[_area_label(paper.get("primary_area") or "General")].append(paper)

    buckets = [{"label": label, "papers": group} for label, group in groups.items()]
    buckets.sort(key=lambda bucket: min(paper.get("rank") or 999 for paper in bucket["papers"]))
    target = min(max(2, config.small_run_sessions), max(1, len(papers)))

    while len(buckets) > target:
        buckets.sort(key=lambda bucket: (len(bucket["papers"]), bucket["label"]))
        left = buckets.pop(0)
        right = buckets.pop(0)
        merged = sorted(left["papers"] + right["papers"], key=lambda paper: paper.get("rank") or 999)
        label = left["label"] if len(left["papers"]) >= len(right["papers"]) else right["label"]
        buckets.append({"label": label, "papers": merged})

    while len(buckets) < target:
        buckets.sort(key=lambda bucket: -len(bucket["papers"]))
        if len(buckets[0]["papers"]) < 2:
            break
        split_at = max(1, len(buckets[0]["papers"]) // 2)
        keep = buckets[0]["papers"][:split_at]
        move = buckets[0]["papers"][split_at:]
        buckets[0] = {"label": buckets[0]["label"], "papers": keep}
        buckets.append({"label": buckets[0]["label"], "papers": move})

    buckets.sort(key=lambda bucket: min(paper.get("rank") or 999 for paper in bucket["papers"]))
    sessions = []
    for index, bucket in enumerate(buckets, start=1):
        session = _session_from_papers(index, bucket["papers"])
        areas = {_area_label(paper.get("primary_area") or "General") for paper in bucket["papers"]}
        if len(areas) > 1:
            session["title"] = f"Lightning session {index}"
            session["track"] = "Mixed topics"
        sessions.append(session)
    return sessions


def _selection_criterion(papers: list[dict[str, Any]], specs: list[BucketSpec]) -> str:
    labels = [paper.get("score_label") for paper in papers if paper.get("score_label")]
    label = labels[0] if labels else "score"
    phrases = {
        "top": f"top {{k}} by highest {label}",
        "bottom": f"bottom {{k}} by lowest {label} among accepted papers",
        "controversial": "{k} with the widest spread between reviewer scores",
    }
    parts = [phrases[spec.id].format(k=spec.k) for spec in specs]
    return "; ".join(parts) if parts else f"highest {label}"


def _session_from_papers(index: int, papers: list[dict[str, Any]]) -> dict[str, Any]:
    areas = [_area_label(paper.get("primary_area") or "General") for paper in papers]
    label = max(set(areas), key=areas.count)
    duration = sum(float(paper.get("duration_sec") or 180) for paper in papers)
    return {
        "id": f"session-{index:02d}",
        "title": label,
        "track": label,
        "paper_ids": [paper["id"] for paper in papers],
        "paper_count": len(papers),
        "duration_sec": round(duration, 1),
    }


def _area_label(area: str) -> str:
    cleaned = re.sub(r"\s+", " ", area).strip()
    if not cleaned:
        return "General machine learning"
    return cleaned[0].upper() + cleaned[1:]


def _update_index(config: ConferenceConfig, paper_count: int = 0, selection_label: str = "") -> None:
    index_path = config.repo_root / "web" / "public" / "conferences" / "index.json"
    index = read_json(index_path, {"conferences": []})
    conferences = [item for item in index.get("conferences", []) if item.get("id") != config.id]
    conferences.append(
        {
            "id": config.id,
            "name": config.name,
            "short_name": config.short_name,
            "year": config.year,
            "tagline": config.tagline,
            "location": config.location,
            "dates": config.dates,
            "manifest": f"{config.id}/conference.json",
            "paper_count": paper_count,
            "selection": selection_label,
        }
    )
    conferences.sort(key=lambda item: (-int(item.get("year") or 0), item.get("name") or ""))
    write_json(index_path, {"conferences": conferences})
