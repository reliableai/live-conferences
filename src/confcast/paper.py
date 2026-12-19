"""Normalized paper record shared by every conference source and pipeline stage."""

from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass, field
from typing import Any


def _opt_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _opt_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


@dataclass
class Paper:
    """Conference-agnostic paper record.

    Sources fill this schema. Extract, script, render, schedule, and the web app
    read only these fields, plus the stage outputs written beside each paper.

    Review statistics (`score_*`, `review_scores`) are filled by sources that can
    see individual reviews. The selection layer fills `selection_*`.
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
    review_scores: list[float] = field(default_factory=list)
    score_mean: float | None = None
    score_min: float | None = None
    score_max: float | None = None
    score_std: float | None = None
    score_spread: float | None = None
    selection_bucket: str = ""
    selection_label: str = ""
    selection_rank: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def set_review_scores(self, scores: list[float]) -> None:
        """Record individual review scores and derive the summary statistics.

        `score_std` is the population standard deviation and `score_spread` is
        `max - min`. With a single review the spread is 0.
        """
        values = [float(value) for value in scores]
        self.review_scores = values
        if not values:
            self.score_mean = self.score_min = self.score_max = self.score_std = self.score_spread = None
            return
        self.score_mean = round(sum(values) / len(values), 4)
        self.score_min = min(values)
        self.score_max = max(values)
        self.score_std = round(statistics.pstdev(values), 4)
        self.score_spread = round(self.score_max - self.score_min, 4)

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
        extra = dict(raw.get("extra") or {})
        review_scores = raw.get("review_scores")
        if review_scores is None:
            review_scores = extra.get("ratings") or []
        paper = cls(
            id=str(raw.get("id") or ""),
            title=str(raw.get("title") or ""),
            authors=list(raw.get("authors") or []),
            abstract=str(raw.get("abstract") or ""),
            primary_area=str(raw.get("primary_area") or "General"),
            keywords=list(raw.get("keywords") or []),
            pdf_url=str(raw.get("pdf_url") or ""),
            landing_url=str(landing),
            score=_opt_float(score),
            score_label=str(raw.get("score_label") or "score"),
            score_scale_max=_opt_float(raw.get("score_scale_max")),
            rank=_opt_int(raw.get("rank")),
            venue=str(raw.get("venue") or ""),
            decision=str(raw.get("decision") or ""),
            selection_bucket=str(raw.get("selection_bucket") or ""),
            selection_label=str(raw.get("selection_label") or ""),
            selection_rank=_opt_int(raw.get("selection_rank")),
            extra=extra,
        )
        paper.set_review_scores([float(value) for value in review_scores])
        if not review_scores:
            paper.score_mean = _opt_float(raw.get("score_mean"))
            paper.score_min = _opt_float(raw.get("score_min"))
            paper.score_max = _opt_float(raw.get("score_max"))
            paper.score_std = _opt_float(raw.get("score_std"))
            paper.score_spread = _opt_float(raw.get("score_spread"))
        return paper
