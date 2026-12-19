from __future__ import annotations

from pathlib import Path

import typer

from confcast.config import load_config
from confcast.pipeline import run_all
from confcast.stages.extract import run_extract
from confcast.stages.fetch import run_fetch
from confcast.stages.render import run_render
from confcast.stages.schedule import run_schedule
from confcast.stages.script import run_script

app = typer.Typer(help="Build a virtual conference from accepted papers.", no_args_is_help=True)

ConfigOption = typer.Option("configs/iclr2027.yaml", "--config", "-c", help="Conference YAML config.")
LimitOption = typer.Option(None, "--limit", "-n", help="Override the number of top papers to include.")
ForceOption = typer.Option(False, "--force", help="Ignore cached stage outputs and rebuild.")


def _config(config: Path, limit: int | None):
    return load_config(config, limit=limit)


@app.command()
def fetch(config: Path = ConfigOption, limit: int | None = LimitOption, force: bool = ForceOption) -> None:
    """Fetch accepted papers, score them, and keep the top N."""
    run_fetch(_config(config, limit), force=force)


@app.command()
def extract(config: Path = ConfigOption, limit: int | None = LimitOption, force: bool = ForceOption) -> None:
    """Download PDFs and extract text plus figures."""
    run_extract(_config(config, limit), force=force)


@app.command()
def script(config: Path = ConfigOption, limit: int | None = LimitOption, force: bool = ForceOption) -> None:
    """Write lightning-talk scripts, slide metadata, and narration text."""
    run_script(_config(config, limit), force=force)


@app.command()
def render(config: Path = ConfigOption, limit: int | None = LimitOption, force: bool = ForceOption) -> None:
    """Synthesize narration and assemble MP4 talks with captions."""
    run_render(_config(config, limit), force=force)


@app.command()
def schedule(config: Path = ConfigOption, limit: int | None = LimitOption) -> None:
    """Cluster papers into sessions and publish the web manifest."""
    run_schedule(_config(config, limit))


@app.command("run-all")
def run_all_command(config: Path = ConfigOption, limit: int | None = LimitOption, force: bool = ForceOption) -> None:
    """Run fetch, extract, script, render, and schedule."""
    run_all(_config(config, limit), force=force)


if __name__ == "__main__":
    app()
