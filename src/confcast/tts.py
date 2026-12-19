from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import requests


def synthesize(text: str, dest: Path, voice: str, provider: str = "edge") -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    chosen = (os.environ.get("CONFCAST_TTS_PROVIDER") or provider or "edge").lower()
    if chosen == "openai" and os.environ.get("OPENAI_API_KEY"):
        _openai_tts(text, dest)
        return
    if chosen == "elevenlabs" and os.environ.get("ELEVENLABS_API_KEY"):
        _elevenlabs_tts(text, dest)
        return
    _edge_tts(text, dest, voice)


def _edge_tts(text: str, dest: Path, voice: str, attempts: int = 6) -> None:
    """Edge TTS drops connections now and then, so retry with backoff."""
    import edge_tts

    async def _run() -> None:
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(str(dest))

    for attempt in range(attempts):
        try:
            asyncio.run(_run())
            if dest.exists() and dest.stat().st_size > 0:
                return
        except Exception as exc:
            if attempt == attempts - 1:
                dest.unlink(missing_ok=True)
                raise
            print(f"Edge TTS failed ({type(exc).__name__}), retrying…", flush=True)
        dest.unlink(missing_ok=True)
        time.sleep(min(60, 5 * 2 ** attempt))
    raise RuntimeError("Edge TTS produced no audio")


def _openai_tts(text: str, dest: Path) -> None:
    response = requests.post(
        "https://api.openai.com/v1/audio/speech",
        headers={
            "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={
            "model": os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
            "voice": os.environ.get("OPENAI_TTS_VOICE", "alloy"),
            "input": text,
            "format": "mp3",
        },
        timeout=120,
    )
    response.raise_for_status()
    dest.write_bytes(response.content)


def _elevenlabs_tts(text: str, dest: Path) -> None:
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        headers={
            "xi-api-key": os.environ["ELEVENLABS_API_KEY"],
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        json={"text": text, "model_id": os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")},
        timeout=120,
    )
    response.raise_for_status()
    dest.write_bytes(response.content)
