"""
audio_manager.py — Audio Asset & Quality Manager for NoorPost Ultimate

Enforces strict fail-closed audio rules:
- Personal owner tracks (my own 1.mp3, Fall my own 2.mp3) for Hadith and Dua.
- Quran recitation isolation (original recitation without music).
- Zero silent fallbacks (silence.mp3 is strictly forbidden).
- Quality validation via ffprobe and ffmpeg volumedetect (fails closed if tools are missing).
"""
from __future__ import annotations

import os
import re
import json
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

import config
from logger import log

AUDIO_DIR = config.BASE_DIR / "assets" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)


def _resolve_path(file_path: str | Path) -> Path:
    p = Path(file_path)
    if not p.is_absolute():
        p = config.BASE_DIR / p
    return p.resolve()


def validate_audio_file(
    file_path: str | Path,
    min_bytes: int = 5000,
    min_mean_volume_db: float = -45.0,
) -> Dict[str, Any]:
    """
    Validate that an audio file exists, has valid size, has an audio stream via ffprobe,
    and is not silent (mean_volume > -45.0 dB).
    Fails closed: missing FFmpeg/FFprobe or any analysis failure raises RuntimeError.
    """
    p = _resolve_path(file_path)

    if not p.is_file():
        raise FileNotFoundError(f"Audio file does not exist: {p}")

    size = p.stat().st_size
    if size < min_bytes:
        raise RuntimeError(f"Audio file is undersized ({size} bytes < {min_bytes}): {p}")

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        raise RuntimeError("ffprobe and ffmpeg are required for audio validation; failing closed.")

    cmd = [
        ffprobe, "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=index,codec_name,duration,channels,sample_rate",
        "-of", "json",
        str(p)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed to inspect audio file {p.name}: {res.stderr.strip()[-500:]}")

    try:
        data = json.loads(res.stdout or "{}")
        streams = data.get("streams", [])
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe returned invalid JSON metadata for {p.name}") from exc

    if not streams:
        raise RuntimeError(f"No audio stream found in {p.name}")

    stream = streams[0]
    codec = stream.get("codec_name", "unknown")
    try:
        dur = float(stream.get("duration") or 0.0)
    except (TypeError, ValueError):
        dur = 0.0

    channels = int(stream.get("channels") or 0)
    if dur <= 0.0 or channels <= 0:
        raise RuntimeError(f"Audio stream has invalid duration ({dur}s) or channels ({channels}): {p.name}")

    # Volume signal check using ffmpeg volumedetect
    vol_cmd = [
        ffmpeg, "-hide_banner", "-nostats", "-i", str(p),
        "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-",
    ]
    vol_res = subprocess.run(vol_cmd, capture_output=True, text=True, timeout=30)
    vol_text = (vol_res.stderr or "") + (vol_res.stdout or "")
    match = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", vol_text)
    if vol_res.returncode != 0 or not match:
        raise RuntimeError(f"Audio volumedetect signal analysis failed for {p.name}: {vol_text[-500:]}")

    mean_vol = float(match.group(1))
    if mean_vol <= min_mean_volume_db:
        raise RuntimeError(
            f"Audio file is silent or too quiet ({mean_vol:.1f} dB <= {min_mean_volume_db:.1f} dB): {p.name}"
        )

    return {
        "path": str(p),
        "codec": codec,
        "duration": dur,
        "sample_rate": stream.get("sample_rate"),
        "channels": channels,
        "mean_volume_db": mean_vol,
        "size_bytes": size,
    }


def validate_mp4_audio(
    video_path: str | Path,
    expected_min_duration: float = 1.0,
    min_mean_volume_db: float = -45.0,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Comprehensive fail-closed validation of rendered MP4:
    1. Video file exists and is non-empty (>= 10,000 bytes).
    2. FFmpeg and FFprobe must be installed (fails closed if missing).
    3. ffprobe detects at least one video and one audio stream.
    4. Audio signal analysis (volumedetect): mean_volume must be > -45 dB.
    5. Returns (True, msg, meta) on success, or (False, error_msg, {}) on failure.
    """
    p = _resolve_path(video_path)

    if not p.is_file():
        return False, f"Video file not found: {p}", {}

    if p.stat().st_size < 10000:
        return False, f"Video file corrupted or too small ({p.stat().st_size} bytes)", {}

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        return False, "ffprobe and ffmpeg are required for MP4 audio validation; failing closed", {}

    try:
        cmd = [
            ffprobe, "-v", "error",
            "-show_streams",
            "-show_format",
            "-of", "json",
            str(p)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if res.returncode != 0:
            return False, f"ffprobe stream inspection failed: {res.stderr.strip()}", {}

        data = json.loads(res.stdout or "{}")
        streams = data.get("streams", [])
        format_info = data.get("format", {})

        video_streams = [s for s in streams if s.get("codec_type") == "video"]
        audio_streams = [s for s in streams if s.get("codec_type") == "audio"]

        if not video_streams:
            return False, "Rendered MP4 has no video stream", {}

        if not audio_streams:
            return False, "Rendered MP4 has NO audio stream (silent output is strictly prohibited)", {}

        audio_stream = audio_streams[0]
        audio_codec = audio_stream.get("codec_name", "unknown")
        format_dur = float(format_info.get("duration", 0.0))

        if format_dur < expected_min_duration:
            return False, f"Rendered MP4 duration ({format_dur:.2f}s) is less than expected ({expected_min_duration:.2f}s)", {}

        # Signal check using ffmpeg volumedetect
        vol_cmd = [
            ffmpeg, "-i", str(p),
            "-af", "volumedetect",
            "-f", "null", "-"
        ]
        vol_res = subprocess.run(vol_cmd, capture_output=True, text=True, timeout=25)
        mean_vol = None
        max_vol = None
        for line in vol_res.stderr.splitlines():
            if "mean_volume:" in line:
                try:
                    mean_vol = float(line.split("mean_volume:")[1].replace("dB", "").strip())
                except Exception:
                    pass
            if "max_volume:" in line:
                try:
                    max_vol = float(line.split("max_volume:")[1].replace("dB", "").strip())
                except Exception:
                    pass

        if mean_vol is None:
            return False, "Could not determine audio signal volume in rendered MP4", {}

        if mean_vol <= min_mean_volume_db:
            return False, f"Rendered MP4 is silent or too quiet (mean_volume: {mean_vol:.1f} dB <= {min_mean_volume_db:.1f} dB)", {
                "mean_volume": mean_vol,
                "max_volume": max_vol,
                "audio_codec": audio_codec
            }

        meta = {
            "video_codec": video_streams[0].get("codec_name"),
            "audio_codec": audio_codec,
            "duration": format_dur,
            "size_bytes": p.stat().st_size,
            "mean_volume_db": mean_vol,
            "max_volume_db": max_vol
        }

        log(f"✅ MP4 Audio Validation passed: codec={audio_codec}, dur={format_dur:.1f}s, vol={mean_vol:.1f}dB")
        return True, "MP4 audio and video streams valid and audible", meta

    except Exception as e:
        log(f"⚠️  Audio validation exception: {e}", level="WARNING")
        return False, f"Validation exception: {e}", {}


def generate_silence(*args, **kwargs) -> None:
    """Strictly disabled — silence fallback is prohibited."""
    raise RuntimeError("Silent fallback is strictly disabled by Islamic audio policy.")


def get_audio_file(*args, **kwargs) -> str:
    """Strictly disabled — random audio fallback is prohibited."""
    raise RuntimeError("Direct get_audio_file is deprecated; use nasheed_engine for verified audio.")
