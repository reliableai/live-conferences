"""Multi-bucket paper selection shared by every conference source.

A conference YAML can ask for several buckets of papers:

```yaml
selection:
  top_k: 40            # highest mean score
  bottom_k: 10         # lowest mean score among accepted papers (borderline accepts)
  controversial_k: 0   # widest disagreement between reviewers
```

Buckets are filled in the order top, bottom, controversial. Each bucket draws
only from papers that no earlier bucket picked, so a paper never appears twice
and every bucket keeps its requested size while enough candidates remain.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Sequence

from confcast.paper import Paper

TOP = "top"
BOTTOM = "bottom"
CONTROVERSIAL = "controversial"
BUCKET_ORDER = (TOP, BOTTOM, CONTROVERSIAL)

DEFAULT_LABELS = {
    TOP: "Top {k}",
    BOTTOM: "Bottom {k} · Borderline",
    CONTROVERSIAL: "Controversial {k}",
}


@dataclass(frozen=True)
class BucketSpec:
    id: str
    k: int
    label: str


def build_specs(sizes: dict[str, int], labels: dict[str, str] | None = None) -> list[BucketSpec]:
    """Turn `{bucket: k}` into ordered specs, skipping empty buckets."""
    labels = labels or {}
    specs = []
    for bucket in BUCKET_ORDER:
        k = int(sizes.get(bucket) or 0)
        if k <= 0:
            continue
        template = labels.get(bucket) or DEFAULT_LABELS[bucket]
        specs.append(BucketSpec(id=bucket, k=k, label=template.format(k=k)))
    return specs


def scale_sizes(sizes: dict[str, int], total: int) -> dict[str, int]:
    """Rescale bucket sizes to sum to `total` (largest-remainder rounding).

    Used by `--limit N`, so a small trial run still samples every bucket.
    """
    active = {bucket: int(k) for bucket, k in sizes.items() if int(k) > 0}
    current = sum(active.values())
    if total <= 0 or not active or current == total:
        return {bucket: int(sizes.get(bucket) or 0) for bucket in BUCKET_ORDER}
    if len(active) == 1:
        only = next(iter(active))
        return {bucket: (total if bucket == only else 0) for bucket in BUCKET_ORDER}

    exact = {bucket: k * total / current for bucket, k in active.items()}
    scaled = {bucket: int(value) for bucket, value in exact.items()}
    if total >= len(active):
        for bucket in scaled:
            scaled[bucket] = max(1, scaled[bucket])
    remainder = total - sum(scaled.values())
    by_fraction = sorted(active, key=lambda b: (-(exact[b] - int(exact[b])), BUCKET_ORDER.index(b)))
    while remainder > 0:
        for bucket in by_fraction:
            if remainder <= 0:
                break
            scaled[bucket] += 1
            remainder -= 1
    by_size = sorted(active, key=lambda b: (-scaled[b], -BUCKET_ORDER.index(b)))
    while remainder < 0:
        for bucket in by_size:
            if remainder >= 0:
                break
            if scaled[bucket] > 1 or total < len(active):
                scaled[bucket] -= 1
                remainder += 1
    return {bucket: scaled.get(bucket, 0) for bucket in BUCKET_ORDER}


def _score(paper: Paper) -> float:
    return float(paper.score if paper.score is not None else paper.score_mean or 0.0)


def _top_order(papers: Iterable[Paper]) -> list[Paper]:
    return sorted(papers, key=lambda p: (-_score(p), p.title.lower(), p.id))


def _bottom_order(papers: Iterable[Paper]) -> list[Paper]:
    return sorted(
        papers,
        key=lambda p: (_score(p), p.score_min if p.score_min is not None else 0.0, p.title.lower(), p.id),
    )


def _controversial_order(papers: Iterable[Paper]) -> list[Paper]:
    eligible = [p for p in papers if len(p.review_scores) >= 2]
    return sorted(
        eligible,
        key=lambda p: (-(p.score_std or 0.0), -(p.score_spread or 0.0), -_score(p), p.title.lower(), p.id),
    )


def select_buckets(
    papers: Sequence[Paper],
    specs: Sequence[BucketSpec],
    top_order: Callable[[list[Paper]], list[Paper]] | None = None,
    min_reviews: int = 0,
) -> list[Paper]:
    """Pick papers for each bucket and stamp `selection_*` plus program `rank`.

    `top_order` lets a source supply its own best-first ordering (for example
    OpenReview breaks ties with reviewer confidence). Papers without a score are
    never selected, and neither are papers whose known review count is below
    `min_reviews` (sources without per-review data are not filtered). The returned list is in program order: all of the top
    bucket, then bottom, then controversial. Within the top bucket
    `selection_rank` 1 is the best paper. Within the bottom bucket
    `selection_rank` 1 is the lowest-scoring paper, and within controversial it
    is the widest disagreement.
    """
    pool = [
        p
        for p in papers
        if p.score is not None and (not p.review_scores or len(p.review_scores) >= min_reviews)
    ]
    orderings: dict[str, Callable[[list[Paper]], list[Paper]]] = {
        TOP: top_order or _top_order,
        BOTTOM: _bottom_order,
        CONTROVERSIAL: _controversial_order,
    }
    taken: set[str] = set()
    selected: list[Paper] = []
    for spec in specs:
        candidates = [p for p in pool if p.id not in taken]
        picked = orderings[spec.id](candidates)[: spec.k]
        for position, paper in enumerate(picked, start=1):
            paper.selection_bucket = spec.id
            paper.selection_label = spec.label
            paper.selection_rank = position
            taken.add(paper.id)
            selected.append(paper)
    for program_rank, paper in enumerate(selected, start=1):
        paper.rank = program_rank
    return selected


def summarize_buckets(papers: Sequence[Any], specs: Sequence[BucketSpec]) -> list[dict[str, Any]]:
    """Per-bucket counts and score ranges for the web manifest and run logs.

    Accepts `Paper` objects or their dict form.
    """

    def get(item: Any, key: str) -> Any:
        return item.get(key) if isinstance(item, dict) else getattr(item, key, None)

    summary = []
    for spec in specs:
        members = [p for p in papers if get(p, "selection_bucket") == spec.id]
        means = [float(get(p, "score") if get(p, "score") is not None else get(p, "mean_score")) for p in members]
        mins = [get(p, "score_min") for p in members if get(p, "score_min") is not None]
        maxs = [get(p, "score_max") for p in members if get(p, "score_max") is not None]
        summary.append(
            {
                "id": spec.id,
                "label": spec.label,
                "k": spec.k,
                "count": len(members),
                "mean_score_min": round(min(means), 4) if means else None,
                "mean_score_max": round(max(means), 4) if means else None,
                "review_score_min": min(mins) if mins else None,
                "review_score_max": max(maxs) if maxs else None,
            }
        )
    return summary
