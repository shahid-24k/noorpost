"""
roblox_3d_renderer.py — Deterministic Three.js + Playwright + FFmpeg 3D Roblox Story Renderer
for NoorPost (1080x1920 9:16 Reels & YouTube Shorts).
"""
from __future__ import annotations

import json
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config
from logger import log

SCENE_HTML_PATH = config.BASE_DIR / "assets" / "roblox" / "scene.html"
NARRATOR_VOICE = "en-US-GuyNeural"


def _clean_tts_text(text: str) -> str:
    """Make Islamic symbols and citations natural for spoken narration."""
    t = str(text or "").replace("ﷺ", "peace be upon him").replace("·", " ")
    t = t.replace("Qur'an", "Quran").replace("du'a", "dua").replace("Fajr", "Fadjr").replace("Shahid", "Shaahid")
    return " ".join(t.split()).strip()


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        stderr=subprocess.DEVNULL,
    ).decode().strip()
    return float(out)


def _synthesize_beat_audio(text: str, out_path: Path) -> Tuple[bool, List[Dict[str, Any]]]:
    """
    Synthesize spoken narration for one beat via edge_tts (en-US-BrianNeural)
    and capture exact word-level timestamps for 3-4 word viral captions.
    Falls back to Windows System.Speech if offline.
    """
    clean = _clean_tts_text(text)
    if not clean:
        return False, []

    try:
        import asyncio
        import edge_tts

        word_events: List[Dict[str, Any]] = []

        async def _gen():
            comm = edge_tts.Communicate(clean, NARRATOR_VOICE, rate="+16%", pitch="+6Hz", boundary="WordBoundary")
            with open(out_path, "wb") as f:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        word_events.append({
                            "text": str(chunk["text"]).strip(),
                            "offset": float(chunk["offset"]) / 10_000_000.0,
                            "duration": float(chunk["duration"]) / 10_000_000.0,
                        })

        asyncio.run(_gen())
        if out_path.is_file() and out_path.stat().st_size > 1000:
            return True, word_events
    except Exception as exc:
        log(f"edge_tts fallback to System.Speech ({exc})", level="WARNING")

    try:
        wav_path = out_path.with_suffix(".wav")
        safe_text = clean.replace("'", "''")
        safe_out = str(wav_path).replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            f"$s.SetOutputToWaveFile('{safe_out}'); "
            f"$s.Speak('{safe_text}'); "
            "$s.Dispose()"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=20,
        )
        if res.returncode == 0 and wav_path.is_file() and wav_path.stat().st_size > 1000:
            if wav_path != out_path:
                wav_path.replace(out_path)
            return True, []
    except Exception as exc:
        log(f"Narrator TTS failed for beat: {exc}", level="WARNING")
    return False, []


def _build_narrator_and_nasheed_audio(
    story: Dict[str, Any],
    nasheed_path: Path,
    nasheed_start: float,
    out_audio_path: Path,
    is_quran_recitation: bool = False,
) -> Tuple[Dict[str, Any], Path]:
    """
    Generate beat-synced narrator voiceover (en-US-BrianNeural) + word-level caption chunks,
    and mix it cleanly over the background nasheed.
    """
    import shutil
    import tempfile

    beats = [dict(b) for b in (story.get("beats") or [])]
    if not beats or is_quran_recitation:
        return story, nasheed_path

    tmp_dir = Path(tempfile.mkdtemp(prefix="noorpost_narr_"))
    try:
        beat_files: List[Tuple[float, Path]] = []
        cursor = 0.20
        updated_beats: List[Dict[str, Any]] = []
        caption_chunks: List[Dict[str, Any]] = []

        for idx, b in enumerate(beats):
            cap = str(b.get("caption", "")).strip()
            clip_p = tmp_dir / f"beat_{idx}.mp3"
            orig_dur = max(2.2, float(b.get("end", cursor + 3.0)) - float(b.get("start", cursor)))
            ok, word_events = _synthesize_beat_audio(cap, clip_p)
            if ok:
                spoken_dur = _probe_duration(clip_p)
                slot_dur = max(orig_dur, spoken_dur + 0.30)
                beat_files.append((cursor, clip_p))
                if word_events:
                    beat_chunks: List[Dict[str, Any]] = []
                    for i in range(0, len(word_events), 2):
                        grp = word_events[i : i + 2]
                        c_start = cursor + grp[0]["offset"]
                        c_end = cursor + grp[-1]["offset"] + max(0.28, grp[-1]["duration"] + 0.10)
                        words_disp = [
                            "Fajr" if g["text"].lower() in ("fadjr", "fadjer", "fah-jer", "fahjer")
                            else ("Shahid" if g["text"].lower() == "shaahid" else g["text"])
                            for g in grp
                        ]
                        beat_chunks.append({
                            "words": words_disp,
                            "hl": len(words_disp) - 1,
                            "start": round(c_start, 3),
                            "end": round(c_end, 3),
                        })
                    for j in range(len(beat_chunks) - 1):
                        beat_chunks[j]["end"] = beat_chunks[j + 1]["start"]
                    if beat_chunks:
                        beat_chunks[0]["start"] = round(cursor, 3)
                        beat_chunks[-1]["end"] = round(cursor + slot_dur, 3)
                    caption_chunks.extend(beat_chunks)
            else:
                slot_dur = orig_dur
            updated_beats.append({**b, "start": round(cursor, 2), "end": round(cursor + slot_dur, 2)})
            cursor += slot_dur

        if not beat_files:
            return story, nasheed_path

        total_dur = max(float(story.get("duration", 15.0)), cursor + 0.35)
        updated_story = dict(story)
        updated_story["beats"] = updated_beats
        updated_story["caption_chunks"] = caption_chunks
        updated_story["duration"] = round(total_dur, 2)

        # Mix background nasheed (ducked to 0.16) + each delayed narrator beat
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-ss", f"{max(0.0, nasheed_start):.3f}",
            "-t", f"{total_dur:.3f}",
            "-i", str(nasheed_path),
        ]
        filter_parts = [
            f"[0:a]volume=0.16,afade=t=in:st=0:d=0.4,afade=t=out:st={max(0.2, total_dur - 0.8):.2f}:d=0.8[bg]"
        ]
        mix_inputs = ["[bg]"]
        for i, (start_s, bp) in enumerate(beat_files, start=1):
            cmd.extend(["-i", str(bp)])
            delay_ms = int(round(start_s * 1000))
            filter_parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms},volume=1.15[v{i}]")
            mix_inputs.append(f"[v{i}]")

        filter_parts.append(
            f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=0:normalize=0[aout]"
        )
        cmd.extend([
            "-filter_complex", ";".join(filter_parts),
            "-map", "[aout]",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{total_dur:.3f}",
            str(out_audio_path),
        ])
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if res.returncode != 0 or not out_audio_path.is_file():
            log(f"Narrator mix failed, falling back to nasheed only: {res.stderr.decode(errors='replace')[-300:]}", level="WARNING")
            return story, nasheed_path

        log(f"Narrator voiceover ({NARRATOR_VOICE}) mixed with nasheed ({total_dur:.1f}s).")
        return updated_story, out_audio_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def render_roblox_story_mp4(
    story: Dict[str, Any],
    audio_path: str | Path,
    output_video_path: str | Path,
    preview_path: Optional[str | Path] = None,
    cover_path: Optional[str | Path] = None,
    fps: int = 24,
    audio_start: float = 0.0,
    audio_volume: float = 0.35,
    is_quran_recitation: bool = False,
) -> Path:
    """
    Render a 1080x1920 3D Roblox Islamic story video using Three.js in headless Chromium
    (Playwright) and pipe PNG frames directly to FFmpeg with verified audio.
    """
    from playwright.sync_api import sync_playwright

    if not SCENE_HTML_PATH.is_file():
        raise FileNotFoundError(f"Roblox 3D scene template missing: {SCENE_HTML_PATH}")

    audio_p = Path(audio_path)
    if not audio_p.is_file():
        raise FileNotFoundError(f"Audio file missing for Roblox 3D render: {audio_p}")

    out_p = Path(output_video_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    duration = max(6.0, float(story.get("duration", 15.0)))
    beats = story.get("beats") or []
    if beats:
        orig_end = max(float(b.get("end", 0.0)) for b in beats)
        if orig_end > 0 and abs(orig_end - duration) > 0.2:
            scale = duration / orig_end
            story = dict(story)
            story["beats"] = [
                {**b, "start": round(float(b["start"]) * scale, 2), "end": round(float(b["end"]) * scale, 2)}
                for b in beats
            ]
    total_frames = max(int(round(duration * fps)), fps)

    fade_in_a = 0.15 if is_quran_recitation else 0.45
    fade_out_a = 0.25 if is_quran_recitation else 0.85
    fade_out_start = max(0.2, duration - fade_out_a)
    af_str = (
        f"volume={audio_volume:.3f},"
        f"afade=t=in:st=0:d={fade_in_a:.2f},"
        f"afade=t=out:st={fade_out_start:.2f}:d={fade_out_a:.2f}"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-f", "image2pipe",
        "-vcodec", "mjpeg",
        "-r", str(fps),
        "-i", "-",
        *([] if is_quran_recitation else ["-stream_loop", "-1"]),
        "-ss", f"{max(0.0, audio_start):.3f}",
        "-t", f"{duration:.3f}",
        "-i", str(audio_p),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-af", af_str,
        "-vf", "scale=in_range=full:out_range=tv,format=yuv420p",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        str(out_p),
    ]

    import tempfile
    err_log = tempfile.NamedTemporaryFile(delete=False, suffix=".roblox_ffmpeg.log")
    err_log_path = Path(err_log.name)
    err_log.close()
    err_handle = open(err_log_path, "wb")

    log(f"Rendering Roblox 3D Islamic Reel ({fps}fps, {duration:.1f}s): {story.get('title', 'Story')}...")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_handle)
    assert proc.stdin is not None

    mid_frame_idx = min(total_frames - 1, int(duration * 0.4 * fps))
    scene_url = SCENE_HTML_PATH.resolve().as_uri()

    try:
        with sync_playwright() as p:
            launch_kwargs: Dict[str, Any] = {
                "headless": True,
                "args": [
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--allow-file-access-from-files",
                ],
            }
            has_local_browser = False
            for candidate in (
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            ):
                if Path(candidate).is_file():
                    launch_kwargs["executable_path"] = candidate
                    has_local_browser = True
                    break
            if not has_local_browser:
                launch_kwargs["args"].extend(["--use-gl=angle", "--use-angle=swiftshader", "--no-sandbox"])
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            page.goto(scene_url, wait_until="load")
            try:
                page.wait_for_function("window.heroReady === true", timeout=8000)
            except Exception:
                pass
            page.evaluate(f"window.setStory({json.dumps(story, ensure_ascii=False)})")

            for f_idx in range(total_frames):
                t_sec = f_idx / fps
                if f_idx == 0 and cover_path and Path(cover_path).is_file():
                    frame_bytes = Path(cover_path).read_bytes()
                else:
                    page.evaluate(f"window.renderAtTime({t_sec:.4f})")
                    frame_bytes = page.screenshot(type="jpeg", quality=92)
                proc.stdin.write(frame_bytes)

                if preview_path and f_idx == mid_frame_idx:
                    pp = Path(preview_path)
                    pp.parent.mkdir(parents=True, exist_ok=True)
                    pp.write_bytes(frame_bytes)

                if (f_idx + 1) % fps == 0 or f_idx + 1 == total_frames:
                    log(f"Roblox 3D render progress: {f_idx + 1}/{total_frames} frames", level="INFO")

            browser.close()
    finally:
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass

    ret = proc.wait()
    try:
        err_handle.close()
    except Exception:
        pass
    stderr_out = err_log_path.read_text(encoding="utf-8", errors="replace") if err_log_path.is_file() else ""
    try:
        err_log_path.unlink(missing_ok=True)
    except Exception:
        pass
    if ret != 0 or not out_p.is_file() or out_p.stat().st_size < 10_000:
        raise RuntimeError(f"Roblox 3D FFmpeg encoding failed (exit={ret}): {stderr_out[-600:]}")

    log(f"Roblox 3D Reel rendered: {out_p} ({out_p.stat().st_size // 1024} KB)")
    return out_p


def generate_roblox_reel(
    story_or_content: Dict[str, Any],
    fps: int = 24,
    audio_info: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """
    High-level generator: resolves audio, renders 1080x1920 Roblox 3D MP4,
    and validates both video and audio streams.
    Returns (video_path, preview_path).
    """
    from audio_manager import validate_audio_file, validate_mp4_audio
    from nasheed_engine import nasheed_engine
    from quran_audio import get_quran_recitation, is_quranic_content
    from roblox_stories import story_from_content
    from video_generator import validate_video_file

    if "beats" in story_or_content:
        story = dict(story_or_content)
    else:
        story = story_from_content(story_or_content)

    duration = float(story.get("duration", 15.0))
    is_quran = is_quranic_content(story)

    if audio_info and audio_info.get("audio_path"):
        audio_file = str(audio_info["audio_path"])
        audio_start = float(audio_info.get("start_time", 0.0))
        vol = float(audio_info.get("volume", 0.35))
        is_quran = bool(audio_info.get("is_quran_recitation", is_quran))
    elif is_quran:
        audio_res = get_quran_recitation(story)
        audio_file = str(audio_res["audio_path"])
        audio_start = float(audio_res.get("start_time", 0.0))
        vol = float(audio_res.get("volume", 1.0))
        if audio_res.get("duration"):
            duration = max(8.0, float(audio_res["duration"]))
            story["duration"] = duration
    else:
        audio_res = nasheed_engine.prepare_audio_for_video(story, duration)
        if not audio_res or not audio_res.get("audio_path"):
            raise RuntimeError(f"Failed to acquire audio for Roblox 3D story '{story.get('title')}'.")
        audio_file = str(audio_res["audio_path"])
        audio_start = float(audio_res.get("start_time", 0.0))
        vol = float(audio_res.get("volume", 0.35))

    validate_audio_file(audio_file, min_bytes=1000, min_mean_volume_db=-45.0)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    uid = uuid.uuid4().hex[:6]
    base_name = f"noorpost_roblox_{timestamp}_{uid}"
    out_path = config.OUTPUT_DIR / f"{base_name}.mp4"
    preview_path = config.PREVIEWS_DIR / f"preview_{base_name}.jpg"
    cover_path = config.OUTPUT_DIR / f"{base_name}_cover.jpg"
    mixed_audio_path = config.OUTPUT_DIR / f"{base_name}_narrated.m4a"

    try:
        from thumbnail_engine import detect_thumbnail_category, generate_thumbnail, generate_thumbnail_title
        t_cat = detect_thumbnail_category(story)
        t_title = generate_thumbnail_title(story, t_cat)
        generate_thumbnail(story, output_path=cover_path, category_override=t_cat, title_override=t_title)
    except Exception as exc:
        log(f"Warning generating Roblox cover frame: {exc}", level="WARNING")
        cover_path = None

    story, final_audio_file = _build_narrator_and_nasheed_audio(
        story=story,
        nasheed_path=Path(audio_file),
        nasheed_start=audio_start,
        out_audio_path=mixed_audio_path,
        is_quran_recitation=is_quran,
    )
    is_already_mixed = (Path(final_audio_file) == mixed_audio_path)

    try:
        render_roblox_story_mp4(
            story=story,
            audio_path=final_audio_file,
            output_video_path=out_path,
            preview_path=preview_path,
            cover_path=cover_path,
            fps=fps,
            audio_start=0.0 if is_already_mixed else audio_start,
            audio_volume=1.0 if is_already_mixed else vol,
            is_quran_recitation=True if is_already_mixed else is_quran,
        )
    finally:
        if mixed_audio_path.is_file():
            mixed_audio_path.unlink(missing_ok=True)

    v_ok, v_err, _ = validate_video_file(str(out_path))
    if not v_ok:
        raise RuntimeError(f"Roblox 3D video validation failed: {v_err}")

    a_ok, a_err, _ = validate_mp4_audio(str(out_path))
    if not a_ok:
        raise RuntimeError(f"Roblox 3D audio validation failed: {a_err}")

    return str(out_path), str(preview_path)
