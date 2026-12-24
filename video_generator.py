"""
video_generator.py — May Visual Experience & Hardened Video Engine
NoorPost v2.3 (Restored May Baseline + November Audio/Validation Integration)

Preserves the authentic May visual aesthetic:
- 1080x1920 vertical canvas (Instagram Reels 9:16)
- Deep obsidian dark-gold background (#080b10) with centered upper radial glow
- Thin double border (#7a6128)
- Top Bismillah in gold (#c9a84c) with classic triple-point ornaments
- Centered content type badge, shaped Arabic text (Amiri), transliteration, quoted translation
- Source attribution & bottom watermark: 'NoorPost · Authentic Islamic Content'
- Strict fixed-canvas rendering (zero zoom distortion), H.264/AAC yuv420p encoding
- Authentic audio integration (owner personal tracks by mood / exact Qur'an recitation only)
- Fail-closed FFmpeg/FFprobe stream & volume verification
"""

import shutil
import subprocess
import tempfile
import textwrap
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import PIL.Image
if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.Resampling.LANCZOS

from PIL import Image, ImageDraw, ImageFont

try:
    from moviepy.editor import (
        AudioFileClip,
        ImageClip,
        concatenate_audioclips,
        concatenate_videoclips,
    )
except ImportError:
    from moviepy import AudioFileClip, ImageClip, concatenate_audioclips, concatenate_videoclips

import config
from logger import log
from audio_manager import validate_audio_file, validate_mp4_audio
from quran_audio import is_quranic_content, get_quran_recitation
from nasheed_engine import nasheed_engine

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    _ARABIC_RESHAPER = arabic_reshaper.ArabicReshaper(
        configuration={
            "delete_harakat": False,
            "support_ligatures": True,
            "shift_harakat_position": False,
        }
    )
    HAS_ARABIC_SUPPORT = True
except ImportError:
    _ARABIC_RESHAPER = None
    HAS_ARABIC_SUPPORT = False

OUTPUT_DIR = config.OUTPUT_DIR
PREVIEWS_DIR = config.PREVIEWS_DIR
FONTS_DIR = config.FONTS_DIR
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
FONTS_DIR.mkdir(parents=True, exist_ok=True)


THEMES: Dict[str, Dict[str, Any]] = {
    "dark-gold": {
        "name": "Dark Gold (May Classic)",
        "bg": (8, 11, 16),
        "gold": (201, 168, 76),
        "gold_dim": (122, 97, 40),
        "white": (232, 228, 217),
        "dim": (122, 135, 153),
        "bg_hex": "#080b10",
        "gold_hex": "#c9a84c",
        "dim_hex": "#7a8799",
        "white_hex": "#e8e4d9",
        "gdim_hex": "#7a6128",
    },
    "navy": {
        "name": "Navy Gold",
        "bg": (8, 18, 40),
        "gold": (192, 160, 64),
        "gold_dim": (100, 80, 30),
        "white": (220, 230, 255),
        "dim": (100, 120, 160),
        "bg_hex": "#08122a",
        "gold_hex": "#c0a040",
        "dim_hex": "#6478a0",
        "white_hex": "#dce6ff",
        "gdim_hex": "#64501e",
    },
    "green": {
        "name": "Emerald Green",
        "bg": (6, 22, 14),
        "gold": (180, 160, 60),
        "gold_dim": (90, 80, 30),
        "white": (220, 240, 225),
        "dim": (90, 130, 100),
        "bg_hex": "#06160e",
        "gold_hex": "#b4a03c",
        "dim_hex": "#5a8264",
        "white_hex": "#dcf0e1",
        "gdim_hex": "#5a501e",
    },
    "pure-black": {
        "name": "Pure Black",
        "bg": (0, 0, 0),
        "gold": (220, 190, 80),
        "gold_dim": (130, 110, 45),
        "white": (255, 255, 255),
        "dim": (160, 160, 160),
        "bg_hex": "#000000",
        "gold_hex": "#dcc050",
        "dim_hex": "#a0a0a0",
        "white_hex": "#ffffff",
        "gdim_hex": "#826e2d",
    },
}

_THEME_ALIAS_TO_MAY = {
    "dark-gold": "dark-gold",
    "midnight-gold": "dark-gold",
    "midnight": "dark-gold",
    "auto": "dark-gold",
    "navy": "navy",
    "reflective-night": "navy",
    "masjid-elegance": "navy",
    "green": "green",
    "emerald": "green",
    "emerald-serenity": "green",
    "peaceful-nature": "green",
    "pure-black": "pure-black",
    "minimal-white": "dark-gold",
    "ramadan-eid": "dark-gold",
}

PRESETS: Dict[str, Dict[str, Any]] = {
    "fast": {
        "fps": 15,
        "zoom": False,
        "fade_duration": 0.4,
        "ffmpeg_preset": "ultrafast",
        "crf": 23,
        "bitrate": "2500k",
    },
    "balanced": {
        "fps": 24,
        "zoom": False,
        "fade_duration": 0.6,
        "ffmpeg_preset": "fast",
        "crf": 20,
        "bitrate": "4500k",
    },
    "high_quality": {
        "fps": 30,
        "zoom": False,
        "fade_duration": 0.8,
        "ffmpeg_preset": "medium",
        "crf": 18,
        "bitrate": "6500k",
    },
}

ARABIC_FONTS = {
    "amiri": str(FONTS_DIR / "Amiri-Regular.ttf"),
    "amiri_bold": str(FONTS_DIR / "Amiri-Bold.ttf"),
    "scheherazade": str(FONTS_DIR / "Scheherazade-Regular.ttf"),
    "noto": str(FONTS_DIR / "NotoNaskhArabic-Regular.ttf"),
}


def get_font(path: str, size: int) -> ImageFont.ImageFont:
    """Load a TrueType font safely using BASIC layout so arabic_reshaper + bidi are never double-reversed by libraqm."""
    kwargs: Dict[str, Any] = {}
    if hasattr(ImageFont, "Layout") and hasattr(ImageFont.Layout, "BASIC"):
        kwargs["layout_engine"] = ImageFont.Layout.BASIC
    try:
        p = Path(path)
        if p.exists():
            return ImageFont.truetype(str(p), size, **kwargs)
        for cand in FONTS_DIR.glob("*.ttf"):
            if "amiri" in cand.name.lower() or "noto" in cand.name.lower():
                return ImageFont.truetype(str(cand), size, **kwargs)
    except Exception:
        pass
    return ImageFont.load_default()


def resolve_font_path() -> str:
    """Resolve primary Arabic font path."""
    pref = getattr(config, "FONT_MODE", "amiri").lower()
    candidate = Path(ARABIC_FONTS.get(pref, ARABIC_FONTS["amiri"]))
    if candidate.exists():
        return str(candidate)
    default_amiri = FONTS_DIR / "Amiri-Regular.ttf"
    if default_amiri.exists():
        return str(default_amiri)
    for cand in FONTS_DIR.glob("*.ttf"):
        if "amiri" in cand.name.lower() or "noto" in cand.name.lower():
            return str(cand)
    return str(default_amiri)


def resolve_theme(theme_name: Optional[str] = None) -> Dict[str, Any]:
    """Resolve color theme dictionary in May format (default: dark-gold)."""
    if isinstance(theme_name, dict):
        return _normalize_theme_dict(theme_name)
    raw = (theme_name or getattr(config, "THEME_MODE", "dark-gold") or "dark-gold").strip().lower()
    mapped = _THEME_ALIAS_TO_MAY.get(raw.replace("_", "-"), "dark-gold")
    return THEMES.get(mapped, THEMES["dark-gold"])


def _normalize_theme_dict(theme: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize either May theme dict or modern themes.py dict into May palette keys."""
    if "bg" in theme and "white" in theme and "dim" in theme:
        return theme
    bg = theme.get("bg") or theme.get("bg_top") or (8, 11, 16)
    gold = theme.get("gold") or (201, 168, 76)
    gold_dim = theme.get("gold_dim") or (122, 97, 40)
    white = theme.get("white") or theme.get("text_primary") or (232, 228, 217)
    dim = theme.get("dim") or theme.get("text_secondary") or (122, 135, 153)
    return {
        "name": theme.get("name", "Custom May Theme"),
        "bg": bg,
        "gold": gold,
        "gold_dim": gold_dim,
        "white": white,
        "dim": dim,
    }


def shape_arabic(text: str) -> str:
    """Shape Arabic ligatures and resolve RTL bidi ordering while preserving harakat."""
    if not text:
        return ""
    if HAS_ARABIC_SUPPORT and _ARABIC_RESHAPER is not None:
        try:
            reshaped = _ARABIC_RESHAPER.reshape(text)
            return get_display(reshaped)
        except Exception:
            return text
    return text


def measure(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> Tuple[int, int]:
    """Measure pixel width and height of rendered text."""
    try:
        bbox = draw.textbbox((0, 0), text, font=font)
        return bbox[2] - bbox[0], bbox[3] - bbox[1]
    except Exception:
        return len(text) * 12, 36


def wrap_and_shape_arabic(
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
    draw: ImageDraw.ImageDraw,
) -> List[str]:
    """Word-wrap Arabic text accurately by pixel width and return shaped RTL lines."""
    words = text.strip().split()
    if not words:
        return []

    raw_lines: List[str] = []
    current: List[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        display_candidate = shape_arabic(candidate)
        w, _ = measure(draw, display_candidate, font)
        if w <= max_width or not current:
            current.append(word)
        else:
            raw_lines.append(" ".join(current))
            current = [word]
    if current:
        raw_lines.append(" ".join(current))

    return [shape_arabic(line) for line in raw_lines]


def _wrap_latin_px(
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
    draw: ImageDraw.ImageDraw,
) -> List[str]:
    """Word-wrap Latin text accurately using measured font pixel width."""
    words = text.strip().split()
    if not words:
        return []

    lines: List[str] = []
    current: List[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        w, _ = measure(draw, candidate, font)
        if w <= max_width or not current:
            current.append(word)
        else:
            lines.append(" ".join(current))
            current = [word]
    if current:
        lines.append(" ".join(current))
    return lines


def ornament(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    color: Tuple[int, int, int],
    width: int = 220,
) -> None:
    """Draw the classic May triple-point ornamental horizontal divider."""
    draw.line([(cx - width, y), (cx + width, y)], fill=color, width=1)
    draw.ellipse([cx - 5, y - 5, cx + 5, y + 5], fill=color)
    draw.line([(cx - width // 2, y - 10), (cx + width // 2, y - 10)], fill=color, width=1)


def _compute_may_layout(
    dua: Dict[str, Any],
    font_arabic_path: str,
    font_latin_path: str,
    draw: ImageDraw.ImageDraw,
    W: int,
    H: int,
    scene_mode: str,
    show_transliteration: bool,
    show_bismillah: bool,
    show_source: bool,
) -> Dict[str, Any]:
    """
    Calculate May typography layout.
    Uses exact original May proportions when content fits comfortably above H - 140;
    gracefully steps down typography sizes only for extra-long Hadith/Verse passages
    so nothing clips past the bottom double border or overlaps the watermark.
    """
    max_ar_w = W - 180
    max_lat_w = W - 200
    max_y = H - 140

    tiers = [

        {"y0": 120, "bism": 44, "ar": 54, "lg": 32, "sm": 20, "ar_gap": 14, "lat_gap": 14, "tr_gap": 8, "pad": 1.0},

        {"y0": 105, "bism": 42, "ar": 46, "lg": 28, "sm": 19, "ar_gap": 12, "lat_gap": 12, "tr_gap": 7, "pad": 0.9},

        {"y0": 95, "bism": 38, "ar": 38, "lg": 25, "sm": 18, "ar_gap": 10, "lat_gap": 10, "tr_gap": 6, "pad": 0.78},

        {"y0": 85, "bism": 34, "ar": 32, "lg": 22, "sm": 16, "ar_gap": 8, "lat_gap": 8, "tr_gap": 5, "pad": 0.68},
    ]

    ar_raw = str(dua.get("arabic", "")).strip()
    translit = str(dua.get("transliteration", "")).strip()
    trans = str(dua.get("translation", "")).strip()
    src = str(dua.get("source", "")).strip()
    badge_type = str(dua.get("type", dua.get("dua_type", "ISLAMIC REMINDER"))).upper()

    chosen: Optional[Dict[str, Any]] = None

    for t in tiers:
        f_bism = get_font(font_arabic_path, t["bism"])
        f_ar = get_font(font_arabic_path, t["ar"])
        f_lg = get_font(font_latin_path, t["lg"])
        f_sm = get_font(font_latin_path, t["sm"])

        y = t["y0"]
        pad = t["pad"]

        bism_shaped = shape_arabic("بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ") if show_bismillah else ""
        if show_bismillah:
            _, h_b = measure(draw, bism_shaped, f_bism)
            y += h_b + int(20 * pad) + int(28 * pad)

        badge = f"— {badge_type} —"
        _, h_badge = measure(draw, badge, f_sm)
        y += h_badge + int(22 * pad) + int(32 * pad)

        ar_lines: List[str] = []
        if ar_raw and scene_mode in ("full", "scene1_arabic"):
            ar_lines = wrap_and_shape_arabic(ar_raw, f_ar, max_ar_w, draw)
            for l in ar_lines:
                _, lh = measure(draw, l, f_ar)
                y += lh + t["ar_gap"]
            y += int(18 * pad) + int(24 * pad)

        t_lines: List[str] = []
        if show_transliteration and translit and scene_mode in ("full", "scene1_arabic"):
            t_lines = _wrap_latin_px(translit, f_sm, max_lat_w, draw)
            for l in t_lines:
                _, lh = measure(draw, l, f_sm)
                y += lh + t["tr_gap"]
            y += int(18 * pad)

        tr_lines: List[str] = []
        if trans and scene_mode in ("full", "scene2_translation"):
            q_trans = f"“{trans}”"
            tr_lines = _wrap_latin_px(q_trans, f_lg, max_lat_w, draw)
            for l in tr_lines:
                _, lh = measure(draw, l, f_lg)
                y += lh + t["lat_gap"]
            y += int(22 * pad)

        src_lines: List[str] = []
        if show_source and src and scene_mode in ("full", "scene2_translation"):
            y += int(20 * pad)
            src_lines = _wrap_latin_px(f"Source: {src}", f_sm, max_lat_w, draw)
            for l in src_lines:
                _, lh = measure(draw, l, f_sm)
                y += lh + t["tr_gap"]

        chosen = {
            "tier": t,
            "f_bism": f_bism,
            "f_ar": f_ar,
            "f_lg": f_lg,
            "f_sm": f_sm,
            "bism_shaped": bism_shaped,
            "badge": badge,
            "ar_lines": ar_lines,
            "t_lines": t_lines,
            "tr_lines": tr_lines,
            "src_lines": src_lines,
            "end_y": y,
        }
        if y <= max_y:
            break

    assert chosen is not None
    return chosen


def create_frame(
    dua: Dict[str, Any],
    font_path: Optional[str] = None,
    theme: Optional[Dict[str, Any]] = None,
    scene_mode: str = "full",
    show_transliteration: bool = True,
    show_bismillah: bool = True,
    show_source: bool = True,
    show_watermark: bool = True,
) -> Image.Image:
    """
    Render a full-resolution 1080x1920 poster frame using the original May aesthetic:
    - Obsidian dark background (#080b10) with centered radial gold glow
    - Thin double border (#7a6128)
    - Bismillah -> badge -> shaped Arabic -> transliteration -> quoted translation -> source -> watermark
    """
    W = getattr(config, "VIDEO_WIDTH", 1080)
    H = getattr(config, "VIDEO_HEIGHT", 1920)
    cx = W // 2

    resolved_theme = _normalize_theme_dict(theme) if isinstance(theme, dict) else resolve_theme(theme)
    BG = resolved_theme["bg"]
    GOLD = resolved_theme["gold"]
    GDIM = resolved_theme["gold_dim"]
    WHITE = resolved_theme["white"]
    DIM = resolved_theme["dim"]

    font_arabic_path = font_path or resolve_font_path()
    font_latin_path = getattr(config, "FONT_LATIN", str(FONTS_DIR / "NotoSans-VariableFont_wdth,wght.ttf"))
    if not Path(font_latin_path).exists():
        font_latin_path = font_arabic_path

    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)


    for r in range(600, 0, -8):
        ratio = (1 - r / 600) ** 2
        c = tuple(int(BG[i] + (GOLD[i] - BG[i]) * ratio * 0.15) for i in range(3))
        draw.ellipse([cx - r, H // 3 - r // 2, cx + r, H // 3 + r // 2], fill=c)


    p = 40
    draw.rectangle([p, p, W - p, H - p], outline=GDIM, width=1)
    draw.rectangle([p + 14, p + 14, W - p - 14, H - p - 14], outline=GDIM, width=1)

    layout = _compute_may_layout(
        dua=dua,
        font_arabic_path=font_arabic_path,
        font_latin_path=font_latin_path,
        draw=draw,
        W=W,
        H=H,
        scene_mode=scene_mode,
        show_transliteration=show_transliteration,
        show_bismillah=show_bismillah,
        show_source=show_source,
    )

    t = layout["tier"]
    pad = t["pad"]
    f_bism = layout["f_bism"]
    f_ar = layout["f_ar"]
    f_lg = layout["f_lg"]
    f_sm = layout["f_sm"]

    safe_top = int(H * 0.14)
    safe_bottom = int(H * 0.68)
    block_height = layout["end_y"] - t["y0"]
    if block_height <= (safe_bottom - safe_top):
        y = safe_top + ((safe_bottom - safe_top) - block_height) // 2
    else:
        y = max(t["y0"], (H - 140 - block_height) // 2)


    if show_bismillah and layout["bism_shaped"]:
        w_b, h_b = measure(draw, layout["bism_shaped"], f_bism)
        draw.text((cx - w_b // 2, y), layout["bism_shaped"], font=f_bism, fill=GOLD)
        y += h_b + int(20 * pad)
        ornament(draw, cx, y, GDIM, 300)
        y += int(28 * pad)


    w_badge, h_badge = measure(draw, layout["badge"], f_sm)
    draw.text((cx - w_badge // 2, y), layout["badge"], font=f_sm, fill=GDIM)
    y += h_badge + int(22 * pad)
    ornament(draw, cx, y, GDIM, 200)
    y += int(42 * pad)


    if layout["ar_lines"] and scene_mode in ("full", "scene1_arabic"):
        for ar_l in layout["ar_lines"]:
            w_l, h_l = measure(draw, ar_l, f_ar)
            draw.text((cx - w_l // 2, y), ar_l, font=f_ar, fill=GOLD)
            y += h_l + t["ar_gap"]
        y += int(18 * pad)
        ornament(draw, cx, y, GDIM, 250)
        y += int(24 * pad)


    if layout["t_lines"] and scene_mode in ("full", "scene1_arabic"):
        for line in layout["t_lines"]:
            w_t, h_t = measure(draw, line, f_sm)
            draw.text((cx - w_t // 2, y), line, font=f_sm, fill=DIM)
            y += h_t + t["tr_gap"]
        y += int(18 * pad)


    if layout["tr_lines"] and scene_mode in ("full", "scene2_translation"):
        for line in layout["tr_lines"]:
            w_tr, h_tr = measure(draw, line, f_lg)
            draw.text((cx - w_tr // 2, y), line, font=f_lg, fill=WHITE)
            y += h_tr + t["lat_gap"]
        y += int(22 * pad)


    if layout["src_lines"] and scene_mode in ("full", "scene2_translation"):
        ornament(draw, cx, y, GDIM, 180)
        y += int(20 * pad)
        for line in layout["src_lines"]:
            w_s, h_s = measure(draw, line, f_sm)
            draw.text((cx - w_s // 2, y), line, font=f_sm, fill=GDIM)
            y += h_s + t["tr_gap"]


    if scene_mode == "scene1_arabic":
        ind = "— PART 1 · ARABIC —"
        wi, _ = measure(draw, ind, f_sm)
        draw.text((cx - wi // 2, H - 120), ind, font=f_sm, fill=GDIM)
    elif scene_mode == "scene2_translation":
        ind = "— PART 2 · TRANSLATION —"
        wi, _ = measure(draw, ind, f_sm)
        draw.text((cx - wi // 2, H - 120), ind, font=f_sm, fill=GDIM)


    if show_watermark:
        wm = "NoorPost · Authentic Islamic Content"
        w_wm, _ = measure(draw, wm, f_sm)
        draw.text((cx - w_wm // 2, H - 85), wm, font=f_sm, fill=GDIM)

    return img


def render_content_frame(
    content: Dict[str, Any],
    theme: Optional[Dict[str, Any]] = None,
    layout: str = "dua",
    scene_mode: str = "full",
    show_transliteration: bool = True,
    show_bismillah: bool = True,
    show_source: bool = True,
    show_watermark: bool = True,
) -> Image.Image:
    """Backward-compatible wrapper delegating strictly to the authentic May renderer."""
    font_path = resolve_font_path()
    return create_frame(
        dua=content,
        font_path=font_path,
        theme=theme or resolve_theme(),
        scene_mode=scene_mode,
        show_transliteration=show_transliteration,
        show_bismillah=show_bismillah,
        show_source=show_source,
        show_watermark=show_watermark,
    )


def validate_video_file(
    video_path: str,
    expected_width: int = 1080,
    expected_height: int = 1920,
    expected_codec: str = "h264",
    expected_pix_fmt: str = "yuv420p",
    expected_fps: Optional[float] = None,
    expected_min_duration: float = 0.5,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Fail-closed validation of generated MP4:
    1. Exists and non-empty (>= 10 KB)
    2. Dimensions match 1080x1920, H.264, yuv420p, valid duration
    3. Full FFmpeg decode check with zero corrupt frame errors
    """
    p = Path(video_path)
    if not p.exists() or p.stat().st_size < 10000:
        sz = p.stat().st_size if p.exists() else 0
        return False, f"Rendered video missing or undersized ({sz} bytes)", {}

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        log("ffprobe/ffmpeg missing: failing closed on video validation.", level="ERROR")
        return False, "ffprobe and ffmpeg are required for video validation; failing closed.", {}

    import json
    cmd_probe = [
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,pix_fmt,r_frame_rate,duration",
        "-show_entries", "format=duration",
        "-of", "json",
        str(p),
    ]
    try:
        proc = subprocess.run(cmd_probe, capture_output=True, text=True, timeout=15)
        if proc.returncode != 0 or not proc.stdout.strip():
            return False, f"ffprobe stream inspection failed: {proc.stderr.strip()}", {}

        data = json.loads(proc.stdout)
        streams = data.get("streams", [])
        if not streams:
            return False, "No video stream found in rendered MP4", {}

        s = streams[0]
        codec = str(s.get("codec_name", "unknown"))
        w = int(s.get("width") or 0)
        h = int(s.get("height") or 0)
        pix_fmt = str(s.get("pix_fmt") or "unknown")
        dur = float(s.get("duration") or data.get("format", {}).get("duration") or 0.0)

        fps_str = str(s.get("r_frame_rate") or "24/1")
        try:
            num, den = fps_str.split("/")
            fps = float(num) / float(den) if float(den) else 24.0
        except Exception:
            fps = 24.0

        if w != expected_width or h != expected_height:
            return False, f"Invalid dimensions: {w}x{h} (expected {expected_width}x{expected_height})", {}
        if expected_codec and codec.lower() != expected_codec.lower():
            return False, f"Invalid codec: {codec} (expected {expected_codec})", {}
        if expected_pix_fmt and pix_fmt.lower() != expected_pix_fmt.lower():
            return False, f"Invalid pixel format: {pix_fmt} (expected {expected_pix_fmt})", {}
        if dur < expected_min_duration:
            return False, f"Invalid duration: {dur:.2f}s (< {expected_min_duration:.2f}s)", {}
        if expected_fps and abs(fps - float(expected_fps)) > 1.5:
            return False, f"FPS mismatch: {fps:.1f} vs {expected_fps}", {}

        cmd_decode = [ffmpeg, "-v", "error", "-i", str(p), "-f", "null", "-"]
        dec = subprocess.run(cmd_decode, capture_output=True, text=True, timeout=25)
        if dec.returncode != 0 or "corrupt" in dec.stderr.lower() or "invalid" in dec.stderr.lower():
            return False, f"FFmpeg video decoding verification failed: {dec.stderr.strip()}", {}

        meta = {
            "width": w,
            "height": h,
            "codec": codec,
            "pix_fmt": pix_fmt,
            "fps": fps,
            "duration": dur,
            "size_bytes": p.stat().st_size,
        }
        log(f"Video stream verified: {codec} {w}x{h} {pix_fmt} @ {fps:.1f}fps ({dur:.1f}s)")
        return True, "Video stream verified successfully", meta
    except Exception as e:
        return False, f"Video validation exception: {e}", {}


def generate_video(
    content: Dict[str, Any],
    theme: Optional[str] = None,
    layout: Optional[str] = None,
    preset: Optional[str] = None,
    duration: Optional[int] = None,
    enable_audio: bool = True,
    enable_animations: Optional[bool] = None,
    show_transliteration: Optional[bool] = None,
    show_bismillah: bool = True,
    show_source: bool = True,
    show_watermark: bool = True,
    audio_info: Optional[Dict[str, Any]] = None,
    theme_name: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Produce a complete 1080x1920 May-aesthetic video with verified authentic audio
    and fail-closed post-render inspection. Returns (video_path, preview_path).
    """
    if not enable_audio:
        raise RuntimeError("Audio cannot be disabled for a publishable NoorPost Reel.")

    chosen_theme_arg = theme_name or theme or getattr(config, "THEME_MODE", "dark-gold")
    resolved_theme = resolve_theme(chosen_theme_arg)
    preset_name = preset or getattr(config, "DEFAULT_PRESET", "balanced")
    preset_cfg = PRESETS.get(preset_name, PRESETS["balanced"])
    font_path = resolve_font_path()

    if show_transliteration is None:
        show_transliteration = getattr(config, "SHOW_TRANSLITERATION", True)

    dua_type = content.get("type", content.get("dua_type", "Authentic Content"))
    source_ref = content.get("source", "Sahih")
    log(f"Generating {preset_name.upper()} May video: [{dua_type}] {source_ref} (Theme: {resolved_theme.get('name', 'Dark Gold')})")


    is_quran = is_quranic_content(content)
    explicit_duration = duration
    target_duration = float(duration) if duration is not None else float(getattr(config, "VIDEO_DURATION", 15))

    audio_file: Optional[str] = None
    start_time = 0.0
    end_time: Optional[float] = None
    vol = float(getattr(config, "AUDIO_VOLUME", 0.35))
    should_loop = True

    if audio_info and audio_info.get("audio_path"):
        audio_file = str(audio_info["audio_path"])
        start_time = float(audio_info.get("start_time", 0.0))
        end_time = float(audio_info["end_time"]) if audio_info.get("end_time") is not None else None
        vol = float(audio_info.get("volume", vol))
        is_quran = bool(audio_info.get("is_quran_recitation", is_quran))
        should_loop = bool(audio_info.get("loop", not is_quran))
    elif is_quran:
        audio_res = get_quran_recitation(content)
        audio_file = str(audio_res["audio_path"])
        start_time = float(audio_res.get("start_time", 0.0))
        vol = float(audio_res.get("volume", 1.0))
        should_loop = False
        if audio_res.get("timing_segments") and not content.get("timing_segments"):
            content["timing_segments"] = audio_res["timing_segments"]
    else:
        audio_res = nasheed_engine.prepare_audio_for_video(content, target_duration)
        if not audio_res or not audio_res.get("audio_path"):
            raise RuntimeError(
                f"Failed to acquire required personal audio for '{source_ref}'. Silent fallback is prohibited."
            )
        audio_file = str(audio_res["audio_path"])
        start_time = float(audio_res.get("start_time", 0.0))
        end_time = float(audio_res["end_time"]) if audio_res.get("end_time") is not None else None
        vol = float(audio_res.get("volume", vol))
        should_loop = bool(audio_res.get("loop", True))

    if not audio_file or not Path(audio_file).is_file():
        raise RuntimeError(f"Required audio file missing: {audio_file}. Generation blocked.")

    validate_audio_file(audio_file, min_bytes=1000, min_mean_volume_db=-45.0)

    audio_clip = AudioFileClip(str(audio_file))
    clips_to_close = [audio_clip]

    try:
        if is_quran:

            if explicit_duration is None:
                target_duration = max(3.0, float(audio_clip.duration))
            else:

                target_duration = max(float(explicit_duration), min(float(audio_clip.duration), float(explicit_duration)))
                if float(audio_clip.duration) > target_duration and float(explicit_duration) >= 5.0:
                    target_duration = float(audio_clip.duration)
            final_audio = audio_clip.subclip(0, min(target_duration, audio_clip.duration)).volumex(vol)
            log(f"Qur'an recitation attached: {Path(audio_file).name} (dur: {target_duration:.2f}s, vol: {vol})")
        else:
            if audio_clip.duration > start_time:
                avail_end = min(audio_clip.duration, end_time) if end_time and end_time > start_time else audio_clip.duration
                segment = audio_clip.subclip(start_time, avail_end)
            else:
                segment = audio_clip

            if segment.duration < target_duration and should_loop and segment.duration > 0.2:
                repeats = int(target_duration // segment.duration) + 1
                looped = concatenate_audioclips([segment] * repeats)
                clips_to_close.append(looped)
                segment = looped.subclip(0, target_duration)
            else:
                segment = segment.subclip(0, min(target_duration, segment.duration))

            fade_in = min(0.8, target_duration / 5.0)
            fade_out = min(1.5, target_duration / 4.0)
            final_audio = segment.volumex(vol).audio_fadein(fade_in).audio_fadeout(fade_out)
            log(f"Personal audio attached: {Path(audio_file).name} (dur: {target_duration:.1f}s, vol: {vol})")


        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = uuid.uuid4().hex[:6]
        base_name = f"noorpost_{timestamp}_{unique_id}"

        ar_text = str(content.get("arabic", ""))
        tr_text = str(content.get("translation", ""))
        is_extremely_long = len(ar_text) > 260 and len(tr_text) > 240

        preview_img = create_frame(
            dua=content,
            font_path=font_path,
            theme=resolved_theme,
            scene_mode="full" if not is_extremely_long else "scene1_arabic",
            show_transliteration=show_transliteration,
            show_bismillah=show_bismillah,
            show_source=show_source,
            show_watermark=show_watermark,
        )
        preview_path = str(PREVIEWS_DIR / f"preview_{base_name}.jpg")
        preview_img.save(preview_path, "JPEG", quality=92)
        log(f"Preview saved: {preview_path}")

        fps = int(preset_cfg.get("fps", 24))
        out_path = str(OUTPUT_DIR / f"{base_name}.mp4")

        if preset_name in ("balanced", "high_quality") and target_duration >= 3.0:
            from cinematic_renderer import render_cinematic_mp4
            from thumbnail_engine import detect_thumbnail_category

            cat_label = detect_thumbnail_category(content)
            render_cinematic_mp4(
                dua=content,
                category_label=cat_label,
                audio_path=str(audio_file),
                audio_start=start_time,
                duration=target_duration,
                audio_volume=vol,
                is_quran_recitation=is_quran,
                output_video_path=Path(out_path),
                preview_path=Path(preview_path),
                fps=fps,
                crf=int(preset_cfg.get("crf", 19)),
                ffmpeg_preset=str(preset_cfg.get("ffmpeg_preset", "medium")),
                bitrate=str(preset_cfg.get("bitrate", "5000k")),
            )
            v_ok, v_err, v_meta = validate_video_file(out_path)
            if not v_ok:
                raise RuntimeError(f"Generated cinematic video failed validation ({v_err}): {out_path}")
            a_ok, a_err, a_meta = validate_mp4_audio(out_path)
            if not a_ok:
                raise RuntimeError(f"Generated cinematic video failed audio validation ({a_err}): {out_path}")
            log(f"Cinematic Reel produced and verified: {out_path} ({Path(out_path).stat().st_size // 1024} KB)")
            return out_path, preview_path

        with tempfile.TemporaryDirectory(prefix="noorpost_may_") as tmp_dir:
            tmp_path = Path(tmp_dir)

            if not is_extremely_long:
                f_path = tmp_path / "may_frame.png"
                preview_img.save(str(f_path))
                video_clip = ImageClip(str(f_path), duration=target_duration)
                clips_to_close.append(video_clip)
            else:
                s2_img = create_frame(
                    dua=content,
                    font_path=font_path,
                    theme=resolved_theme,
                    scene_mode="scene2_translation",
                    show_transliteration=show_transliteration,
                    show_bismillah=show_bismillah,
                    show_source=show_source,
                    show_watermark=show_watermark,
                )
                p1 = tmp_path / "scene1.png"
                p2 = tmp_path / "scene2.png"
                preview_img.save(str(p1))
                s2_img.save(str(p2))
                half_d = target_duration / 2.0
                c1 = ImageClip(str(p1), duration=half_d).fadein(0.5).fadeout(0.5)
                c2 = ImageClip(str(p2), duration=half_d).fadein(0.5).fadeout(0.5)
                video_clip = concatenate_videoclips([c1, c2])
                clips_to_close.extend([c1, c2, video_clip])

            video_clip = video_clip.set_fps(fps).set_audio(final_audio)
            log(f"Encoding 1080x1920 May video ({preset_name} preset, {fps} fps, {target_duration:.1f}s)...")

            ffmpeg_params = [
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                "-crf", str(preset_cfg.get("crf", 20)),
                "-preset", preset_cfg.get("ffmpeg_preset", "fast"),
            ]
            video_clip.write_videofile(
                out_path,
                codec="libx264",
                audio_codec="aac",
                bitrate=preset_cfg.get("bitrate", "4500k"),
                logger=None,
                ffmpeg_params=ffmpeg_params,
            )
    finally:
        for c in reversed(clips_to_close):
            try:
                c.close()
            except Exception:
                pass


    v_ok, v_err, _ = validate_video_file(
        out_path,
        expected_width=getattr(config, "VIDEO_WIDTH", 1080),
        expected_height=getattr(config, "VIDEO_HEIGHT", 1920),
        expected_codec="h264",
        expected_pix_fmt="yuv420p",
        expected_fps=fps,
        expected_min_duration=min(0.8, target_duration * 0.8),
    )
    if not v_ok:
        Path(out_path).unlink(missing_ok=True)
        raise RuntimeError(f"Rendered video failed visual validation: {v_err}")

    a_ok, a_err, _ = validate_mp4_audio(out_path, expected_min_duration=min(0.8, target_duration * 0.8))
    if not a_ok:
        Path(out_path).unlink(missing_ok=True)
        raise RuntimeError(f"Rendered video failed audio validation: {a_err}")

    file_size_kb = Path(out_path).stat().st_size // 1024
    log(f"May-style video produced and verified: {out_path} ({file_size_kb} KB)")
    return out_path, preview_path
