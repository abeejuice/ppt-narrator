"""Convert approved narration scripts into per-slide MP3 clips via OpenAI TTS."""
import json
import subprocess
from pathlib import Path

from openai import OpenAI

_MODEL = "tts-1"
_VOICE = "alloy"


def synthesize_one(client: OpenAI, script: str, index: int, out_dir) -> dict:
    """Generate one MP3 for one script. Returns {path, duration_seconds}."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    mp3_path = out_dir / f"slide_{index:03d}.mp3"
    response = client.audio.speech.create(model=_MODEL, voice=_VOICE, input=script)
    response.write_to_file(mp3_path)
    return {"path": mp3_path, "duration_seconds": _probe_duration(mp3_path)}


def synthesize(client: OpenAI, scripts, out_dir):
    """Generate one MP3 per script. Returns a list of {path, duration_seconds} dicts."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    clips = []
    for index, script in enumerate(scripts):
        mp3_path = out_dir / f"slide_{index:03d}.mp3"
        response = client.audio.speech.create(model=_MODEL, voice=_VOICE, input=script)
        response.write_to_file(mp3_path)
        clips.append({"path": mp3_path, "duration_seconds": _probe_duration(mp3_path)})
    return clips


def _probe_duration(media_path):
    """Read clip duration in seconds using ffprobe (ships alongside ffmpeg)."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json", str(media_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(json.loads(result.stdout)["format"]["duration"])
