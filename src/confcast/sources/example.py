"""Copy-paste skeleton for a new conference paper source.

This module is not registered. To add a venue:

1. Copy this file to `src/confcast/sources/myvenue.py`.
2. Rename the class and set `name`.
3. Implement `discover()` and `download_pdf()`.
4. Register the class in `src/confcast/sources/__init__.py`.
5. Point a conference YAML file at `source: myvenue`.

`discover()` must return normalized `Paper` objects. Downstream stages never
see venue-specific APIs, HTML, or CSV columns.
"""

from __future__ import annotations

from pathlib import Path

from confcast.paper import Paper
from confcast.sources.base import PaperSource


class ExampleSource(PaperSource):
    name = "example"

    def discover(self, force: bool = False) -> list[Paper]:
        # Replace this with the venue's real paper list and ranking signal.
        # Examples: OpenReview mean score, Semantic Scholar citations, or a
        # curator-supplied score from a JSON/CSV manifest.
        options = self.config.source_options
        listing_url = options.get("listing_url", "")
        raise NotImplementedError(
            "ExampleSource is a template. Implement paper discovery and ranking "
            f"for {listing_url or self.config.name}."
        )

    def download_pdf(self, paper: Paper, dest: Path) -> None:
        raise NotImplementedError("Download the PDF from paper.pdf_url into dest.")
