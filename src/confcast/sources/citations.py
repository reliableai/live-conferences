"""Example stub for citation and social-buzz ranking.

Use this pattern when a venue publishes a paper list but no reviewer scores.
A typical implementation would:
- start from a manifest, proceedings page, or OpenReview dump of accepted titles
- resolve each title on Semantic Scholar and/or arXiv
- set `score` to citations, influential citations, or a blend with public buzz
- keep the raw signals in `paper.extra` so the ranking can be audited

This file is a stub. Copy it, fill in `discover`, and register the new class.
"""

from __future__ import annotations

from pathlib import Path

from confcast.paper import Paper
from confcast.sources.base import PaperSource


class CitationBuzzSource(PaperSource):
    name = "citations"

    def discover(self, force: bool = False) -> list[Paper]:
        raise NotImplementedError(
            "The citations source is a documented stub. "
            "Resolve accepted papers against Semantic Scholar or arXiv, "
            "then rank by citations or social buzz. See README.md."
        )

    def rank(self, papers: list[Paper]) -> list[Paper]:
        # Example of a source-specific ranking hook. A real implementation can
        # blend citation count with recency or social attention here.
        return super().rank(papers)

    def download_pdf(self, paper: Paper, dest: Path) -> None:
        raise NotImplementedError("Citation-source PDF download is part of the source stub.")
