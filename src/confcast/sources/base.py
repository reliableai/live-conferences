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

    def select(self, limit: int, force: bool = False) -> list[Paper]:
        ranked = self.rank(self.discover(force=force))
        selected = []
        for index, paper in enumerate(ranked[:limit], start=1):
            paper.rank = index
            selected.append(paper)
        return selected

    @abstractmethod
    def download_pdf(self, paper: Paper, dest: Path) -> None:
        """Download the paper PDF to `dest`."""

    def close(self) -> None:
        """Release network sessions, browsers, or other source resources."""
        return None
