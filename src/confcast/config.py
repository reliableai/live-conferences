from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from confcast.selection import BUCKET_ORDER, BucketSpec, build_specs, scale_sizes


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass
class ConferenceConfig:
    raw: dict[str, Any]
    path: Path
    id: str
    name: str
    short_name: str
    year: int
    tagline: str
    location: str
    dates: str
    website: str
    source: str
    source_options: dict[str, Any]
    limit: int
    work_dir: Path
    web_dir: Path
    video_width: int
    video_height: int
    video_fps: int
    tts_provider: str
    tts_voice: str
    target_words: int
    min_words: int
    max_words: int
    papers_per_session: int
    small_run_sessions: int
    openreview: dict[str, Any] = field(default_factory=dict)
    top_k: int = 0
    bottom_k: int = 0
    controversial_k: int = 0
    bucket_labels: dict[str, str] = field(default_factory=dict)
    min_reviews: int = 0
    video_crf: int = 27
    video_preset: str = "slow"
    audio_bitrate: str = "64k"

    @property
    def repo_root(self) -> Path:
        return _repo_root()

    @property
    def selection_specs(self) -> list[BucketSpec]:
        return build_specs(
            {"top": self.top_k, "bottom": self.bottom_k, "controversial": self.controversial_k},
            self.bucket_labels,
        )


def load_config(path: str | Path, limit: int | None = None) -> ConferenceConfig:
    config_path = Path(path).expanduser().resolve()
    raw = yaml.safe_load(config_path.read_text()) or {}
    root = _repo_root()
    selection = raw.get("selection") or {}
    paths = raw.get("paths") or {}
    video = raw.get("video") or {}
    tts = raw.get("tts") or {}
    script = raw.get("script") or {}
    sessions = raw.get("sessions") or {}
    sizes = _bucket_sizes(selection)
    if limit is not None:
        sizes = scale_sizes(sizes, int(limit))
    chosen_limit = sum(sizes.values())

    work_dir = Path(paths.get("work_dir", f"data/{raw['id']}"))
    web_dir = Path(paths.get("web_dir", f"web/public/conferences/{raw['id']}"))
    if not work_dir.is_absolute():
        work_dir = root / work_dir
    if not web_dir.is_absolute():
        web_dir = root / web_dir

    return ConferenceConfig(
        raw=raw,
        path=config_path,
        id=str(raw["id"]),
        name=str(raw["name"]),
        short_name=str(raw.get("short_name") or raw["name"]),
        year=int(raw.get("year") or 0),
        tagline=str(raw.get("tagline") or ""),
        location=str(raw.get("location") or ""),
        dates=str(raw.get("dates") or ""),
        website=str(raw.get("website") or ""),
        source=str(raw.get("source") or raw.get("adapter") or "openreview"),
        source_options=dict(raw.get("source_options") or raw.get("openreview") or raw.get("manifest") or {}),
        limit=chosen_limit,
        top_k=sizes["top"],
        bottom_k=sizes["bottom"],
        controversial_k=sizes["controversial"],
        min_reviews=int(selection.get("min_reviews", 0)),
        bucket_labels={str(k): str(v) for k, v in (selection.get("labels") or {}).items()},
        video_crf=int(video.get("crf", 27)),
        video_preset=str(video.get("preset", "slow")),
        audio_bitrate=str(video.get("audio_bitrate", "64k")),
        work_dir=work_dir,
        web_dir=web_dir,
        video_width=int(video.get("width", 1920)),
        video_height=int(video.get("height", 1080)),
        video_fps=int(video.get("fps", 30)),
        tts_provider=str(tts.get("provider", "edge")),
        tts_voice=str(tts.get("voice", "en-US-AndrewNeural")),
        target_words=int(script.get("target_words", 430)),
        min_words=int(script.get("min_words", 390)),
        max_words=int(script.get("max_words", 470)),
        papers_per_session=int(sessions.get("papers_per_session", 6)),
        small_run_sessions=int(sessions.get("small_run_sessions", 3)),
        openreview=dict(raw.get("openreview") or {}),
    )


def _bucket_sizes(selection: dict[str, Any]) -> dict[str, int]:
    """Read `top_k` / `bottom_k` / `controversial_k`; legacy `limit` means `top_k`."""
    sizes = {bucket: int(selection.get(f"{bucket}_k") or 0) for bucket in BUCKET_ORDER}
    if not any(sizes.values()):
        sizes["top"] = int(selection.get("limit", 100))
    return sizes
