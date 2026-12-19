"""Compatibility alias. New code should import from `confcast.sources.openreview`."""

from confcast.sources.openreview import OpenReviewSource as OpenReviewAdapter
from confcast.sources.openreview import parse_rating

__all__ = ["OpenReviewAdapter", "parse_rating"]
