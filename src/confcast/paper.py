"""Normalized paper record shared by every conference source and pipeline stage."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Paper:
    """Conference-agnostic paper record.

    Sources fill this schema. Extract, script, render, schedule, and the web app
    read only these fields, plus the stage outputs written beside each paper.
    """

    id: str
    title: str
    authors: list[str] = field(default_factory=list)
    abstract: str = ""
    primary_area: str = "General"
    keywords: list[str] = field(default_factory=list)
    pdf_url: str = ""
    landing_url: str = ""
    score: float | None = None
    score_label: str = "score"
    score_scale_max: float | None = None
    rank: int | None = None
    venue: str = ""
    decision: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        # Compatibility aliases used by earlier stage outputs and the web player.
        payload["mean_score"] = self.score
        payload["forum_url"] = self.landing_url
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Paper":
        score = raw.get("score", raw.get("mean_score"))
        landing = raw.get("landing_url") or raw.get("forum_url") or ""
        known = {
            "id": str(raw.get("id") or ""),
            "title": str(raw.get("title") or ""),
            "authors": list(raw.get("authors") or []),
            "abstract": str(raw.get("abstract") or ""),
            "primary_area": str(raw.get("primary_area") or "General"),
            "keywords": list(raw.get("keywords") or []),
            "pdf_url": str(raw.get("pdf_url") or ""),
            "landing_url": str(landing),
            "score": float(score) if score is not None and score != "" else None,
            "score_label": str(raw.get("score_label") or "score"),
            "score_scale_max": float(raw["score_scale_max"]) if raw.get("score_scale_max") not in (None, "") else None,
            "rank": int(raw["rank"]) if raw.get("rank") not in (None, "") else None,
            "venue": str(raw.get("venue") or ""),
            "decision": str(raw.get("decision") or ""),
            "extra": dict(raw.get("extra") or {}),
        }
        return cls(**known)
