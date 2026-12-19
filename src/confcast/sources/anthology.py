"""Example stub for ACL Anthology and similar proceedings sites.

This source is intentionally incomplete. It shows the shape of a proceedings
plugin: collect the accepted papers from a public program page or anthology
volume, then rank them with a signal that the venue actually has. ACL-style
venues usually do not publish OpenReview scores, so a practical ranking is
Semantic Scholar citation count, with arXiv age and optional social buzz as
tie-breakers.

To turn this stub into a working source:
1. Fetch the proceedings index for `source_options.anthology_id`
   (for example `2024.acl-long`).
2. Normalize each entry into `Paper` with title, authors, abstract, PDF URL,
   and anthology landing URL.
3. Look up each paper in Semantic Scholar or another citation API and set
   `paper.score` to the citation count, or to a blended buzz score.
4. Register nothing else: this class is already registered as `anthology`.
"""

from __future__ import annotations

from pathlib import Path

from confcast.paper import Paper
from confcast.sources.base import PaperSource


class AnthologySource(PaperSource):
    name = "anthology"

    def discover(self, force: bool = False) -> list[Paper]:
        anthology_id = (self.config.source_options or {}).get("anthology_id", "<anthology-id>")
        raise NotImplementedError(
            "The anthology source is a documented stub. "
            f"Implement proceedings collection and citation ranking for {anthology_id}. "
            "See README.md, section 'Write a new paper source'."
        )

    def download_pdf(self, paper: Paper, dest: Path) -> None:
        raise NotImplementedError("Anthology PDF download is part of the source stub.")
