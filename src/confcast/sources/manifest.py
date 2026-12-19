"""Local JSON or CSV manifest source for arbitrary venues.

Use this when a conference already has a curated list of papers, or when the
right ranking was decided outside ConfCast. The manifest supplies metadata,
PDF URLs, and an optional score. If scores are missing, manifest order is used.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from urllib.parse import urlparse

import requests

from confcast.paper import Paper
from confcast.sources.base import PaperSource


class ManifestSource(PaperSource):
    name = "manifest"

    def discover(self, force: bool = False) -> list[Paper]:
        options = self.config.source_options
        manifest_path = Path(options.get("path") or "")
        if not manifest_path.is_absolute():
            manifest_path = self.config.repo_root / manifest_path
        if not manifest_path.exists():
            raise SystemExit(f"Manifest not found: {manifest_path}")

        rows = _read_manifest(manifest_path)
        papers = []
        for index, row in enumerate(rows):
            score = row.get("score")
            if score in (None, ""):
                # Preserve curator order when no external score is supplied.
                score = float(len(rows) - index)
            authors = row.get("authors") or []
            if isinstance(authors, str):
                authors = [part.strip() for part in authors.replace(";", ",").split(",") if part.strip()]
            keywords = row.get("keywords") or []
            if isinstance(keywords, str):
                keywords = [part.strip() for part in keywords.replace(";", ",").split(",") if part.strip()]
            paper_id = str(row.get("id") or f"paper-{index + 1}")
            paper = (
                Paper(
                    id=paper_id,
                    title=str(row.get("title") or paper_id),
                    authors=authors,
                    abstract=str(row.get("abstract") or ""),
                    primary_area=str(row.get("primary_area") or row.get("topic") or "General"),
                    keywords=keywords,
                    pdf_url=str(row.get("pdf_url") or row.get("pdf") or ""),
                    landing_url=str(row.get("landing_url") or row.get("url") or ""),
                    score=float(score),
                    score_label=str(options.get("score_label") or row.get("score_label") or "manifest score"),
                    score_scale_max=_optional_float(row.get("score_scale_max") or options.get("score_scale_max")),
                    venue=str(row.get("venue") or self.config.name),
                    decision=str(row.get("decision") or "accepted"),
                    extra={"manifest_row": index},
                )
            )
            reviews = _score_list(row.get("review_scores"))
            if reviews:
                paper.set_review_scores(reviews)
            papers.append(paper)
        return papers

    def download_pdf(self, paper: Paper, dest: Path) -> None:
        if dest.exists() and dest.stat().st_size > 1000:
            return
        if not paper.pdf_url:
            raise SystemExit(f"Manifest paper {paper.id} has no pdf_url")
        parsed = urlparse(paper.pdf_url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if parsed.scheme in ("", "file"):
            source = Path(parsed.path)
            if not source.is_absolute():
                source = self.config.repo_root / source
            dest.write_bytes(source.read_bytes())
            return
        response = requests.get(paper.pdf_url, timeout=120)
        response.raise_for_status()
        dest.write_bytes(response.content)


def _read_manifest(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with path.open(newline="") as handle:
            return list(csv.DictReader(handle))
    payload = json.loads(path.read_text())
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("papers"), list):
        return payload["papers"]
    raise SystemExit(f"Manifest {path} must be a CSV, a JSON list, or JSON with a papers list")


def _optional_float(value) -> float | None:
    if value in (None, ""):
        return None
    return float(value)


def _score_list(value) -> list[float]:
    """Accept a JSON list or a `7;8;6` style string of individual review scores."""
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = [part for part in value.replace(",", ";").split(";") if part.strip()]
    return [float(part) for part in value]
