from __future__ import annotations

from confcast.config import ConferenceConfig
from confcast.stages.extract import run_extract
from confcast.stages.fetch import run_fetch
from confcast.stages.render import run_render
from confcast.stages.schedule import run_schedule
from confcast.stages.script import run_script


def run_all(config: ConferenceConfig, force: bool = False) -> None:
    run_fetch(config, force=force)
    run_extract(config, force=force)
    run_script(config, force=force)
    run_render(config, force=force)
    run_schedule(config)
