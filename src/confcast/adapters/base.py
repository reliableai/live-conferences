"""Compatibility alias. New code should import `PaperSource` from `confcast.sources`."""

from confcast.sources.base import PaperSource as ConferenceAdapter

__all__ = ["ConferenceAdapter"]
