from __future__ import annotations

from confcast.config import ConferenceConfig
from confcast.io_utils import ensure_dir, write_json
from confcast.sources import get_source


def run_fetch(config: ConferenceConfig, force: bool = False) -> list[dict]:
    ensure_dir(config.work_dir)
    source = get_source(config.source)(config)
    try:
        papers = source.select(config.limit, force=force)
    finally:
        source.close()
    payload = [paper.to_dict() for paper in papers]
    write_json(config.work_dir / "selected_papers.json", payload)
    write_json(config.work_dir / "ranked_accepted.json", payload)
    print(f"Selected {len(payload)} papers for {config.name} via {config.source}", flush=True)
    for paper in papers:
        score = f"{paper.score:.2f}" if paper.score is not None else "n/a"
        print(f"  #{paper.rank:>3}  {score}  {paper.title}", flush=True)
    return payload
