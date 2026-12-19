"""Compatibility aliases. New code should import from `confcast.sources`."""

from confcast.sources import SOURCES, get_source
from confcast.sources.base import PaperSource as ConferenceAdapter
from confcast.sources.openreview import OpenReviewSource as OpenReviewAdapter

ADAPTERS = SOURCES


def get_adapter(name: str):
    return get_source(name)
