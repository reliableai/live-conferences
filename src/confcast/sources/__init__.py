"""Paper source plugin registry.

Add a conference strategy by writing a `PaperSource` subclass and registering
it here. Conference YAML selects the plugin with `source: <name>`.
"""

from confcast.sources.anthology import AnthologySource
from confcast.sources.base import PaperSource
from confcast.sources.citations import CitationBuzzSource
from confcast.sources.manifest import ManifestSource
from confcast.sources.openreview import OpenReviewSource

SOURCES: dict[str, type[PaperSource]] = {
    OpenReviewSource.name: OpenReviewSource,
    ManifestSource.name: ManifestSource,
    AnthologySource.name: AnthologySource,
    CitationBuzzSource.name: CitationBuzzSource,
}


def register_source(source_cls: type[PaperSource]) -> type[PaperSource]:
    SOURCES[source_cls.name] = source_cls
    return source_cls


def get_source(name: str) -> type[PaperSource]:
    try:
        return SOURCES[name]
    except KeyError as exc:
        known = ", ".join(sorted(SOURCES))
        raise SystemExit(f"Unknown paper source '{name}'. Known sources: {known}") from exc
