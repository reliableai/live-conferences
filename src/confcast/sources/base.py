"""Pluggable paper source interface.

A conference chooses how to find and rank papers. Downstream stages never talk
to OpenReview, the ACL Anthology, or a CSV file directly. They only consume
normalized `Paper` records and ask the source to download a PDF.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from confcast.config import ConferenceConfig
from confcast.paper import Paper
from confcast.selection import build_specs, scale_sizes, select_buckets


class PaperSource(ABC):
    """Discover, rank, and retrieve papers for one conference."""

    name = "base"

    def __init__(self, config: ConferenceConfig):
        self.config = config

    @abstractmethod
    def discover(self, force: bool = False) -> list[Paper]:
        """Return candidate papers with ranking scores already filled in."""

    def rank(self, papers: list[Paper]) -> list[Paper]:
        """Sort papers from most to least suitable for the virtual program.

        The default strategy is the numeric `score` computed by `discover`.
        A source can override this when the right ranking is not a simple score,
        for example a blend of citations, venue track, and social attention.
        """
        ranked = [paper for paper in papers if paper.score is not None]
        ranked.sort(key=lambda paper: (-float(paper.score or 0), paper.title.lower(), paper.id))
        return ranked

    def select(self, limit: int | None = None, force: bool = False) -> list[Paper]:
        """Pick the program papers from the configured selection buckets.

        Bucket sizes come from `selection.top_k` / `bottom_k` / `controversial_k`
        in the conference YAML. Passing `limit` rescales them to that total.
        Every source gets bucket selection and per-paper score statistics for free.
        """
        sizes = {"top": self.config.top_k, "bottom": self.config.bottom_k, "controversial": self.config.controversial_k}
        if limit is not None:
            sizes = scale_sizes(sizes, int(limit))
        specs = build_specs(sizes, self.config.bucket_labels)
        papers = self.discover(force=force)
        for paper in papers:
            if paper.score_mean is None and paper.score is not None:
                paper.score_mean = paper.score
        return select_buckets(papers, specs, top_order=self.rank, min_reviews=self.config.min_reviews)

    @abstractmethod
    def download_pdf(self, paper: Paper, dest: Path) -> None:
        """Download the paper PDF to `dest`."""

    def close(self) -> None:
        """Release network sessions, browsers, or other source resources."""
        return None
