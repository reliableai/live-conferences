from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from confcast.config import ConferenceConfig
from confcast.io_utils import ensure_dir, read_json, write_json
from confcast.slides import render_poster, render_slide
from confcast.tts import synthesize


def run_render(config: ConferenceConfig, force: bool = False) -> None:
    papers = read_json(config.work_dir / "selected_papers.json", [])
    if not papers:
        raise SystemExit("No selected papers found. Run `confcast fetch` first.")
    for paper in papers:
        render_paper(config, paper, force=force)


def render_paper(config: ConferenceConfig, paper: dict[str, Any], force: bool = False) -> dict[str, Any]:
    paper_dir = ensure_dir(config.work_dir / "papers" / paper["id"])
    talk_path = paper_dir / "talk.mp4"
    meta_path = paper_dir / "talk.json"
    if talk_path.exists() and meta_path.exists() and not force:
        print(f"Render cached: {paper['title']}", flush=True)
        return read_json(meta_path)

    script = read_json(paper_dir / "script.json")
    extracted = read_json(paper_dir / "extract.json", {})
    if not script:
        raise SystemExit(f"Missing script for {paper['id']}. Run `confcast script` first.")

    figures = {item["id"]: item for item in extracted.get("figures") or []}
    slides = script.get("slides") or []
    slide_dir = ensure_dir(paper_dir / "slides")
    audio_dir = ensure_dir(paper_dir / "audio")
    segment_dir = ensure_dir(paper_dir / "segments")

    timeline = []
    cursor = 0.0
    for index, slide in enumerate(slides):
        figure_path = None
        figure_id = slide.get("figure_id")
        if figure_id and figure_id in figures:
            figure_path = figures[figure_id]["path"]
        elif slide.get("id") == "figure" and figures:
            figure_path = next(iter(figures.values()))["path"]

        slide_path = slide_dir / f"{index:02d}.png"
        render_slide(
            slide_path,
            width=config.video_width,
            height=config.video_height,
            conference=f"{config.short_name} {config.year}",
            kicker=paper.get("primary_area") or config.name,
            title=paper["title"],
            heading=slide.get("heading") or paper["title"],
            bullets=slide.get("bullets") or [],
            figure_path=figure_path if slide.get("id") in {"figure", "results"} else None,
            slide_index=index,
            slide_count=len(slides),
            footer=_slide_footer(paper),
        )

        audio_path = audio_dir / f"{index:02d}.mp3"
        if force or not audio_path.exists() or audio_path.stat().st_size < 1000:
            synthesize(slide.get("narration") or "", audio_path, config.tts_voice, config.tts_provider)
        duration = probe_duration(audio_path)
        segment_path = segment_dir / f"{index:02d}.mp4"
        _segment(slide_path, audio_path, segment_path, config)
        timeline.append(
            {
                "index": index,
                "start": round(cursor, 3),
                "end": round(cursor + duration, 3),
                "heading": slide.get("heading"),
                "narration": slide.get("narration"),
                "slide": str(slide_path),
            }
        )
        cursor += duration

    _concat(segment_dir, talk_path, len(slides))
    vtt_path = paper_dir / "captions.vtt"
    write_vtt(vtt_path, timeline)
    poster_path = paper_dir / "poster.png"
    render_poster(slide_dir / "00.png", poster_path)

    meta = {
        "id": paper["id"],
        "video": str(talk_path),
        "captions": str(vtt_path),
        "poster": str(poster_path),
        "duration_sec": round(cursor, 3),
        "timeline": timeline,
        "transcript": script.get("narration") or "",
    }
    write_json(meta_path, meta)
    print(f"Rendered {paper['title']} ({meta['duration_sec']:.1f}s)", flush=True)
    return meta


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    return float(payload["format"]["duration"])


def write_vtt(path: Path, timeline: list[dict[str, Any]]) -> None:
    lines = ["WEBVTT", ""]
    cue_index = 1
    for item in timeline:
        chunks = _caption_chunks(item.get("narration") or "")
        start = float(item["start"])
        end = float(item["end"])
        span = max(end - start, 0.4)
        for chunk_index, chunk in enumerate(chunks):
            chunk_start = start + span * chunk_index / len(chunks)
            chunk_end = start + span * (chunk_index + 1) / len(chunks)
            lines.append(str(cue_index))
            lines.append(f"{_ts(chunk_start)} --> {_ts(chunk_end)}")
            lines.append(chunk)
            lines.append("")
            cue_index += 1
    path.write_text("\n".join(lines))


def _caption_chunks(text: str, max_words: int = 12) -> list[str]:
    words = (text or "").split()
    if not words:
        return [""]
    return [" ".join(words[index:index + max_words]) for index in range(0, len(words), max_words)]


def _segment(slide: Path, audio: Path, dest: Path, config: ConferenceConfig) -> None:
    """Encode one still slide plus narration as 720p-class H.264/AAC.

    Slides are static, so a low frame rate input and a CRF encode keep each
    three-minute talk to a few megabytes. Narration is mono speech.
    """
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-framerate",
            str(config.video_fps),
            "-i",
            str(slide),
            "-i",
            str(audio),
            "-c:v",
            "libx264",
            "-preset",
            config.video_preset,
            "-tune",
            "stillimage",
            "-crf",
            str(config.video_crf),
            "-g",
            str(config.video_fps * 4),
            "-pix_fmt",
            "yuv420p",
            "-vf",
            f"scale={config.video_width}:{config.video_height}:flags=lanczos",
            "-r",
            str(config.video_fps),
            "-c:a",
            "aac",
            "-ac",
            "1",
            "-b:a",
            config.audio_bitrate,
            "-shortest",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )


def _concat(segment_dir: Path, dest: Path, count: int) -> None:
    list_path = segment_dir / "concat.txt"
    list_path.write_text("".join(f"file '{(segment_dir / f'{i:02d}.mp4').resolve()}'\n" for i in range(count)))
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )


def _ts(seconds: float) -> str:
    millis = int(round(seconds * 1000))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def _slide_footer(paper: dict[str, Any]) -> str:
    score = paper.get("score", paper.get("mean_score"))
    label = paper.get("score_label") or "score"
    parts = [paper.get("selection_label") or f"#{paper.get('rank', '')}"]
    if isinstance(score, (int, float)):
        parts.append(f"{label} {score:.2f}")
    low, high = paper.get("score_min"), paper.get("score_max")
    if low is not None and high is not None:
        parts.append(f"reviews {low:g}\u2013{high:g}")
    return "  \u00b7  ".join(parts)
