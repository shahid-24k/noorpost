"""
cinematic_renderer.py — Studio-grade 1080x1920 Cinematic Islamic Reel Engine
Renders smooth 24/30fps motion graphics directly to FFmpeg without MoviePy stride artifacts:
- Category-graded atmospheric backgrounds with subtle Islamic geometric motifs
- Smooth Ken Burns / parallax drift on background layers
- Drifting warm-gold bokeh light particles
- Choreographed eased reveals for Bismillah, badge, Uthmani Arabic, animated divider,
  transliteration, staggered translation lines, source, and audio-synced progress bar
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config
from logger import log

CATEGORY_PALETTES: Dict[str, Dict[str, Any]] = {
    "DU'A": {
        "bg_top": (8, 28, 24),
        "bg_bottom": (6, 10, 14),
        "glow": (196, 160, 74),
        "gold": (214, 178, 86),
        "gold_dim": (122, 98, 44),
        "white": (244, 239, 226),
        "dim": (166, 182, 176),
        "motif": "arch",
    },
    "QUR'AN": {
        "bg_top": (12, 15, 22),
        "bg_bottom": (6, 8, 12),
        "glow": (210, 172, 76),
        "gold": (220, 184, 88),
        "gold_dim": (130, 104, 44),
        "white": (246, 240, 224),
        "dim": (176, 168, 148),
        "motif": "rosette",
    },
    "HADITH": {
        "bg_top": (8, 30, 22),
        "bg_bottom": (8, 12, 12),
        "glow": (194, 162, 78),
        "gold": (210, 174, 84),
        "gold_dim": (118, 96, 44),
        "white": (242, 238, 226),
        "dim": (160, 178, 168),
        "motif": "double_frame",
    },
    "SUNNAH": {
        "bg_top": (14, 24, 22),
        "bg_bottom": (8, 12, 14),
        "glow": (188, 160, 86),
        "gold": (204, 174, 94),
        "gold_dim": (114, 96, 52),
        "white": (242, 238, 228),
        "dim": (164, 174, 170),
        "motif": "arch",
    },
    "DHIKR": {
        "bg_top": (10, 18, 24),
        "bg_bottom": (6, 9, 13),
        "glow": (186, 164, 94),
        "gold": (204, 178, 102),
        "gold_dim": (108, 94, 54),
        "white": (240, 238, 230),
        "dim": (154, 168, 176),
        "motif": "halo",
    },
    "NASHEED": {
        "bg_top": (12, 22, 32),
        "bg_bottom": (7, 10, 16),
        "glow": (202, 170, 88),
        "gold": (214, 180, 96),
        "gold_dim": (116, 98, 52),
        "white": (244, 240, 230),
        "dim": (164, 176, 190),
        "motif": "horizon",
    },
    "ASMA-UL-HUSNA": {
        "bg_top": (16, 14, 22),
        "bg_bottom": (7, 8, 12),
        "glow": (214, 178, 84),
        "gold": (222, 186, 90),
        "gold_dim": (134, 106, 46),
        "white": (248, 242, 228),
        "dim": (182, 170, 148),
        "motif": "rosette",
    },
    "SEERAH": {
        "bg_top": (20, 18, 16),
        "bg_bottom": (8, 9, 11),
        "glow": (200, 164, 82),
        "gold": (212, 174, 88),
        "gold_dim": (120, 98, 48),
        "white": (244, 238, 224),
        "dim": (176, 166, 150),
        "motif": "arch",
    },
    "ISLAMIC REMINDER": {
        "bg_top": (12, 16, 22),
        "bg_bottom": (6, 8, 12),
        "glow": (202, 168, 80),
        "gold": (214, 178, 86),
        "gold_dim": (120, 96, 44),
        "white": (244, 240, 230),
        "dim": (164, 172, 180),
        "motif": "double_frame",
    },
    "QURAN RECITATION": {
        "bg_top": (8, 24, 22),
        "bg_bottom": (5, 9, 13),
        "glow": (206, 174, 84),
        "gold": (218, 182, 90),
        "gold_dim": (124, 100, 46),
        "white": (244, 240, 228),
        "dim": (162, 180, 174),
        "motif": "rosette",
    },
}


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _alpha_window(t: float, start: float, fade_in: float, duration: float, fade_out: float = 0.7) -> float:
    if t < start:
        return 0.0
    if t < start + fade_in:
        return _ease_out_cubic((t - start) / max(0.05, fade_in))
    if t > duration - fade_out:
        return max(0.0, (duration - t) / max(0.05, fade_out))
    return 1.0


def _build_parallax_background(W: int, H: int, palette: Dict[str, Any]) -> np.ndarray:
    """Create an oversized (1.08x) atmospheric background with radial light and Islamic geometry."""
    BW, BH = int(W * 1.08), int(H * 1.08)
    top = np.array(palette["bg_top"], dtype=np.float32)
    bot = np.array(palette["bg_bottom"], dtype=np.float32)
    glow = np.array(palette["glow"], dtype=np.float32)

    y_norm = np.linspace(0.0, 1.0, BH, dtype=np.float32)[:, None, None]
    base = top[None, None, :] * (1.0 - y_norm) + bot[None, None, :] * y_norm

    yy, xx = np.mgrid[0:BH, 0:BW].astype(np.float32)
    cx, cy = BW * 0.5, BH * 0.36
    dist = np.sqrt(((xx - cx) / (BW * 0.52)) ** 2 + ((yy - cy) / (BH * 0.34)) ** 2)
    radial = np.clip(1.0 - dist, 0.0, 1.0) ** 2.2
    base = base + (glow[None, None, :] - base) * (radial[:, :, None] * 0.16)

    # Subtle edge vignette for depth
    v_dist = np.sqrt(((xx - BW * 0.5) / (BW * 0.65)) ** 2 + ((yy - BH * 0.5) / (BH * 0.65)) ** 2)
    vignette = np.clip(1.0 - (v_dist ** 2.4) * 0.35, 0.55, 1.0)
    base = np.clip(base * vignette[:, :, None], 0, 255).astype(np.uint8)

    img = Image.fromarray(base, mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    g_rgba = (*palette["gold"], 18)
    g_soft = (*palette["gold"], 11)
    ocx, ocy = BW // 2, int(BH * 0.44)

    motif = palette.get("motif", "rosette")
    if motif == "rosette":
        for rad in (340, 460):
            pts = []
            for k in range(16):
                ang = k * math.pi / 8
                r = rad if k % 2 == 0 else rad * 0.78
                pts.append((ocx + r * math.cos(ang), ocy + r * math.sin(ang)))
            odraw.polygon(pts, outline=g_rgba)
        odraw.ellipse([ocx - 240, ocy - 240, ocx + 240, ocy + 240], outline=g_soft, width=2)
    elif motif == "arch":
        odraw.arc([160, 280, BW - 160, 920], start=180, end=360, fill=g_rgba, width=2)
        odraw.line([(160, 600), (160, BH - 260)], fill=g_soft, width=2)
        odraw.line([(BW - 160, 600), (BW - 160, BH - 260)], fill=g_soft, width=2)
    elif motif == "halo":
        for rad in (280, 380, 480):
            odraw.ellipse([ocx - rad, ocy - rad, ocx + rad, ocy + rad], outline=g_soft, width=2)
    else:
        for rad in (360, 440):
            odraw.ellipse([ocx - rad, ocy - rad, ocx + rad, ocy + rad], outline=g_soft, width=2)

    img = Image.alpha_composite(img, overlay).convert("RGB")
    return np.array(img, dtype=np.uint8)


def _render_text_layer(
    W: int,
    H: int,
    lines: List[str],
    font: ImageFont.ImageFont,
    y_start: int,
    gap: int,
    color: Tuple[int, int, int],
) -> Image.Image:
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    cx = W // 2
    y = y_start
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        lw, lh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        # Subtle dark drop shadow for crisp mobile readability
        draw.text((cx - lw // 2 + 2, y + 2), line, font=font, fill=(0, 0, 0, 140))
        draw.text((cx - lw // 2, y), line, font=font, fill=(*color, 255))
        y += lh + gap
    return layer


def _pack_layer(img: Image.Image) -> Tuple[Tuple[int, int, int, int], np.ndarray]:
    """Extract tight non-zero alpha bounding box and RGBA array for fast per-frame compositing."""
    arr = np.array(img, dtype=np.uint8)
    ys, xs = np.nonzero(arr[:, :, 3] > 2)
    if len(ys) == 0:
        return (0, 0, 0, 0), np.zeros((0, 0, 4), dtype=np.uint8)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    return (y0, y1, x0, x1), arr[y0:y1, x0:x1]


def _composite_packed(
    base_arr: np.ndarray,
    packed: Tuple[Tuple[int, int, int, int], np.ndarray],
    alpha: float,
    dy: int = 0,
) -> None:
    if alpha <= 0.01:
        return
    (y0, y1, x0, x1), patch = packed
    if y1 <= y0 or x1 <= x0:
        return
    H, W = base_arr.shape[:2]
    ty0 = y0 + dy
    ty1 = y1 + dy
    if ty1 <= 0 or ty0 >= H:
        return
    sy0 = max(0, -ty0)
    sy1 = (y1 - y0) - max(0, ty1 - H)
    dy0 = max(0, ty0)
    dy1 = min(H, ty1)
    sub = patch[sy0:sy1]
    a = (sub[:, :, 3:4].astype(np.float32) / 255.0) * alpha
    rgb = sub[:, :, :3].astype(np.float32)
    dst = base_arr[dy0:dy1, x0:x1].astype(np.float32)
    base_arr[dy0:dy1, x0:x1] = np.clip(dst * (1.0 - a) + rgb * a, 0, 255).astype(np.uint8)


def _split_words_into_n(text: str, n: int) -> List[str]:
    words = text.strip().split()
    if n <= 1 or len(words) <= 1:
        return [text.strip()] if text.strip() else [""]
    n = min(n, len(words))
    chunks: List[str] = []
    total = len(words)
    for i in range(n):
        start = round(i * total / n)
        end = round((i + 1) * total / n)
        chunks.append(" ".join(words[start:end]))
    return chunks


def _split_clauses_into_n(text: str, n: int) -> List[str]:
    """Split transliteration/translation into N balanced clauses preferring punctuation boundaries."""
    import re
    clean = text.strip()
    if n <= 1 or not clean:
        return [clean] if clean else [""]
    clauses = [c.strip() for c in re.split(r"(?<=[.;?!,])\s+", clean) if c.strip()]
    if len(clauses) == n:
        return clauses
    if len(clauses) > n:
        # Merge shortest adjacent clauses until len == n
        while len(clauses) > n:
            best_i = min(range(len(clauses) - 1), key=lambda i: len(clauses[i]) + len(clauses[i + 1]))
            clauses[best_i : best_i + 2] = [f"{clauses[best_i]} {clauses[best_i + 1]}"]
        return clauses
    return _split_words_into_n(clean, n)


def _split_quran_phrases(
    arabic: str,
    translit: str,
    translation: str,
    duration: float,
    timing_segments: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Build synchronized Qur'an presentation segments.
    - Uses explicit timestamped segments when trustworthy timing data is provided.
    - Otherwise uses a validated waqf-phrase presentation for long multi-clause verses
      or a complete-verse presentation for shorter verses (never claiming word-perfect
      timestamp alignment from estimated text weights).
    """
    import re

    ar_clean = arabic.strip()
    body_start = 0.45
    body_end = max(body_start + 1.0, duration - 0.35)

    if timing_segments and isinstance(timing_segments, list):
        valid_segs = [
            s for s in timing_segments
            if isinstance(s, dict)
            and s.get("arabic")
            and isinstance(s.get("start"), (int, float))
            and isinstance(s.get("end"), (int, float))
            and float(s["end"]) > float(s["start"])
        ]
        if valid_segs:
            n = len(valid_segs)
            tr_chunks = _split_clauses_into_n(translit, n) if translit.strip() else [""] * n
            en_chunks = _split_clauses_into_n(translation, n) if translation.strip() else [""] * n
            return [
                {
                    "arabic": str(seg["arabic"]).strip(),
                    "transliteration": str(seg.get("transliteration") or tr_chunks[idx]).strip(),
                    "translation": str(seg.get("translation") or en_chunks[idx]).strip(),
                    "start": max(body_start, float(seg["start"])),
                    "end": min(body_end, float(seg["end"])),
                    "sync_mode": "timestamped",
                }
                for idx, seg in enumerate(valid_segs)
            ]

    waqf_parts = [p.strip() for p in re.split(r"(?<=[ۖۗۚۛۙ])\s+", ar_clean) if p.strip()]
    ar_chunks: List[str] = []
    if len(waqf_parts) > 1:
        for part in waqf_parts:
            p_words = part.split()
            if len(p_words) > 10:
                sub_n = max(2, (len(p_words) + 7) // 8)
                ar_chunks.extend(_split_words_into_n(part, sub_n))
            else:
                ar_chunks.append(part)
    else:
        ar_chunks = [ar_clean]

    n = len(ar_chunks)
    if n == 1:
        return [{
            "arabic": ar_clean,
            "transliteration": translit.strip(),
            "translation": translation.strip(),
            "start": body_start,
            "end": body_end,
            "sync_mode": "complete_verse",
        }]

    tr_chunks = _split_clauses_into_n(translit, n) if translit.strip() else [""] * n
    en_chunks = _split_clauses_into_n(translation, n) if translation.strip() else [""] * n

    def _weight(s: str) -> int:
        return max(4, sum(1 for c in s if not (0x064B <= ord(c) <= 0x065F or ord(c) == 0x0670)))

    weights = [_weight(c) for c in ar_chunks]
    total_w = sum(weights) or 1
    span = body_end - body_start

    phrases: List[Dict[str, Any]] = []
    cur_t = body_start
    for idx in range(n):
        seg_dur = span * (weights[idx] / total_w)
        phrases.append({
            "arabic": ar_chunks[idx],
            "transliteration": tr_chunks[idx],
            "translation": en_chunks[idx],
            "start": cur_t,
            "end": cur_t + seg_dur,
            "sync_mode": "phrase_paced",
        })
        cur_t += seg_dur
    return phrases


def _render_quran_phrase_packed(
    W: int,
    H: int,
    phrase: Dict[str, Any],
    source_text: str,
    phrase_idx: int,
    total_phrases: int,
    palette: Dict[str, Any],
    font_ar_path: str,
    font_lat_path: str,
) -> Tuple[Tuple[int, int, int, int], np.ndarray]:
    """Pre-render one synchronized Qur'an phrase (Arabic + Transliteration + Translation + Source)."""
    from video_generator import _wrap_latin_px, get_font, measure, ornament, wrap_and_shape_arabic

    cx = W // 2
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    ar_len = len(phrase["arabic"])
    en_len = len(phrase["translation"])
    ar_size = 54 if ar_len < 90 else (46 if ar_len < 160 else 40)
    lg_size = 32 if en_len < 120 else (28 if en_len < 200 else 24)
    sm_size = 21

    f_ar = get_font(font_ar_path, ar_size)
    f_lg = get_font(font_lat_path, lg_size)
    f_sm = get_font(font_lat_path, sm_size)

    max_ar_w = W - 160
    max_lat_w = W - 180

    ar_lines = wrap_and_shape_arabic(phrase["arabic"], f_ar, max_ar_w, draw) if phrase["arabic"] else []
    t_lines = _wrap_latin_px(phrase["transliteration"], f_sm, max_lat_w, draw) if phrase["transliteration"] else []
    en_text = f'“{phrase["translation"]}”' if phrase["translation"] else ""
    tr_lines = _wrap_latin_px(en_text, f_lg, max_lat_w, draw) if en_text else []

    # Measure total height to vertically center inside safe zone (y=380..1360)
    h_total = 0
    for l in ar_lines:
        _, lh = measure(draw, l, f_ar)
        h_total += lh + 16
    if ar_lines:
        h_total += 44
    for l in t_lines:
        _, lh = measure(draw, l, f_sm)
        h_total += lh + 8
    if t_lines:
        h_total += 22
    for l in tr_lines:
        _, lh = measure(draw, l, f_lg)
        h_total += lh + 14
    h_total += 52

    y = max(380, 380 + (960 - h_total) // 2)

    for l in ar_lines:
        wl, hl = measure(draw, l, f_ar)
        draw.text((cx - wl // 2 + 2, y + 2), l, font=f_ar, fill=(0, 0, 0, 150))
        draw.text((cx - wl // 2, y), l, font=f_ar, fill=(*palette["gold"], 255))
        y += hl + 16

    y += 18
    ornament(draw, cx, y, (*palette["gold_dim"], 210), 180)
    y += 28

    if t_lines:
        for l in t_lines:
            wl, hl = measure(draw, l, f_sm)
            draw.text((cx - wl // 2 + 1, y + 1), l, font=f_sm, fill=(0, 0, 0, 130))
            draw.text((cx - wl // 2, y), l, font=f_sm, fill=(*palette["dim"], 255))
            y += hl + 8
        y += 20

    if tr_lines:
        for l in tr_lines:
            wl, hl = measure(draw, l, f_lg)
            draw.text((cx - wl // 2 + 2, y + 2), l, font=f_lg, fill=(0, 0, 0, 145))
            draw.text((cx - wl // 2, y), l, font=f_lg, fill=(*palette["white"], 255))
            y += hl + 14
        y += 22

    if source_text:
        src_label = f"Source: {source_text}" + (f"  •  {phrase_idx + 1}/{total_phrases}" if total_phrases > 1 else "")
        ws, _ = measure(draw, src_label, f_sm)
        draw.text((cx - ws // 2, y), src_label, font=f_sm, fill=(*palette["gold_dim"], 240))

    return _pack_layer(layer)


def render_cinematic_mp4(
    dua: Dict[str, Any],
    category_label: str,
    audio_path: str,
    audio_start: float,
    duration: float,
    audio_volume: float,
    is_quran_recitation: bool,
    output_video_path: Path,
    preview_path: Path,
    fps: int = 24,
    crf: int = 19,
    ffmpeg_preset: str = "medium",
    bitrate: str = "5000k",
) -> None:
    """Render a full 1080x1920 cinematic MP4 via Pillow/NumPy layers + FFmpeg rawvideo pipe."""
    from video_generator import (
        _compute_may_layout,
        get_font,
        measure,
        ornament,
        resolve_font_path,
        shape_arabic,
    )

    W = getattr(config, "VIDEO_WIDTH", 1080)
    H = getattr(config, "VIDEO_HEIGHT", 1920)
    cx = W // 2
    effective_cat = "QURAN RECITATION" if is_quran_recitation else category_label.upper()
    palette = CATEGORY_PALETTES.get(effective_cat, CATEGORY_PALETTES["ISLAMIC REMINDER"])

    font_ar_path = resolve_font_path()
    font_lat_path = getattr(config, "FONT_LATIN", str(config.FONTS_DIR / "NotoSans-VariableFont_wdth,wght.ttf"))
    if not Path(font_lat_path).exists():
        font_lat_path = font_ar_path

    temp_img = Image.new("RGB", (W, H), palette["bg_bottom"])
    temp_draw = ImageDraw.Draw(temp_img)
    layout = _compute_may_layout(
        dua=dua,
        font_arabic_path=font_ar_path,
        font_latin_path=font_lat_path,
        draw=temp_draw,
        W=W,
        H=H,
        scene_mode="full",
        show_transliteration=getattr(config, "SHOW_TRANSLITERATION", True),
        show_bismillah=getattr(config, "SHOW_BISMILLAH", True),
        show_source=True,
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

    # Pre-render static header (Bismillah + Badge) for Qur'an recitation or full layout for others
    phrases_synced: List[Dict[str, Any]] = []
    if is_quran_recitation:
        phrases_synced = _split_quran_phrases(
            arabic=str(dua.get("arabic", "")),
            translit=str(dua.get("transliteration", "")),
            translation=str(dua.get("translation", "")),
            duration=duration,
            timing_segments=dua.get("timing_segments"),
        )

    # Pre-render static frame chrome (double border + watermark)
    chrome_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(chrome_layer)
    p = 40
    cdraw.rectangle([p, p, W - p, H - p], outline=(*palette["gold_dim"], 190), width=2)
    cdraw.rectangle([p + 14, p + 14, W - p - 14, H - p - 14], outline=(*palette["gold_dim"], 120), width=1)
    if getattr(config, "SHOW_WATERMARK", True):
        wm = "NoorPost · @strive_for_jannah7"
        wwm, _ = measure(cdraw, wm, f_sm)
        cdraw.text((cx - wwm // 2, H - 92), wm, font=f_sm, fill=(*palette["gold_dim"], 220))
    chrome_packed = _pack_layer(chrome_layer)

    # Layer 1: Bismillah + Category Badge
    intro_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    idraw = ImageDraw.Draw(intro_layer)
    intro_y = 210 if is_quran_recitation else y
    if getattr(config, "SHOW_BISMILLAH", True) and layout["bism_shaped"]:
        wb, hb = measure(idraw, layout["bism_shaped"], f_bism)
        idraw.text((cx - wb // 2, intro_y), layout["bism_shaped"], font=f_bism, fill=(*palette["gold"], 255))
        intro_y += hb + int(18 * pad)
        ornament(idraw, cx, intro_y, (*palette["gold_dim"], 220), 280)
        intro_y += int(24 * pad)

    badge_text = "— QUR'AN RECITATION —" if is_quran_recitation else layout["badge"]
    wb2, hb2 = measure(idraw, badge_text, f_sm)
    idraw.text((cx - wb2 // 2, intro_y), badge_text, font=f_sm, fill=(*palette["gold_dim"], 255))
    intro_y += hb2 + int(20 * pad)
    ornament(idraw, cx, intro_y, (*palette["gold_dim"], 220), 200)
    intro_y += int(36 * pad)
    intro_packed = _pack_layer(intro_layer)

    phrase_packed_list: List[Tuple[Dict[str, Any], Tuple[Tuple[int, int, int, int], np.ndarray]]] = []
    if is_quran_recitation and phrases_synced:
        src_str = str(dua.get("source", "")).strip()
        for idx_p, phr in enumerate(phrases_synced):
            pk = _render_quran_phrase_packed(
                W=W,
                H=H,
                phrase=phr,
                source_text=src_str,
                phrase_idx=idx_p,
                total_phrases=len(phrases_synced),
                palette=palette,
                font_ar_path=font_ar_path,
                font_lat_path=font_lat_path,
            )
            phrase_packed_list.append((phr, pk))
        ar_packed = ((0, 0, 0, 0), np.zeros((0, 0, 4), dtype=np.uint8))
        t_packed = ar_packed
        tr_line_packed = []
        src_packed = ar_packed
        div_y = 0
    else:
        # Layer 2: Arabic Text
        ar_y = intro_y
        ar_packed = _pack_layer(_render_text_layer(W, H, layout["ar_lines"], f_ar, ar_y, t["ar_gap"], palette["gold"]))
        y_cur = intro_y
        for l in layout["ar_lines"]:
            _, lh = measure(temp_draw, l, f_ar)
            y_cur += lh + t["ar_gap"]

        div_y = y_cur + int(18 * pad)
        y_cur = div_y + int(24 * pad)

        # Layer 3: Transliteration
        t_packed = _pack_layer(_render_text_layer(W, H, layout["t_lines"], f_sm, y_cur, t["tr_gap"], palette["dim"]))
        if layout["t_lines"]:
            for l in layout["t_lines"]:
                _, lh = measure(temp_draw, l, f_sm)
                y_cur += lh + t["tr_gap"]
            y_cur += int(18 * pad)

        # Layer 4: Staggered Translation Lines
        tr_line_packed = []
        tr_y = y_cur
        for line in layout["tr_lines"]:
            tr_line_packed.append(_pack_layer(_render_text_layer(W, H, [line], f_lg, tr_y, t["lat_gap"], palette["white"])))
            _, lh = measure(temp_draw, line, f_lg)
            tr_y += lh + t["lat_gap"]
        if layout["tr_lines"]:
            y_cur = tr_y + int(22 * pad)

        # Layer 5: Source Attribution
        src_y = y_cur + int(20 * pad)
        src_packed = _pack_layer(_render_text_layer(W, H, layout["src_lines"], f_sm, src_y, t["tr_gap"], palette["gold_dim"]))

    bg_oversized = _build_parallax_background(W, H, palette)
    BH, BW = bg_oversized.shape[:2]
    max_dx = BW - W
    max_dy = BH - H

    # Deterministic floating gold dust motes
    rng = np.random.default_rng(abs(hash(dua.get("source", "noorpost"))) % (2**31))
    num_motes = 24
    mote_x0 = rng.uniform(80, W - 80, size=num_motes)
    mote_y0 = rng.uniform(120, H - 120, size=num_motes)
    mote_speed = rng.uniform(18.0, 42.0, size=num_motes)
    mote_rad = rng.integers(2, 5, size=num_motes)
    mote_phase = rng.uniform(0, 2 * math.pi, size=num_motes)

    total_frames = max(int(round(duration * fps)), fps)

    # Build FFmpeg command reading rawvideo RGB24 from stdin and audio from file
    output_video_path.parent.mkdir(parents=True, exist_ok=True)
    fade_in_a = 0.15 if is_quran_recitation else 0.45
    fade_out_a = 0.25 if is_quran_recitation else 0.85
    fade_out_start = max(0.2, duration - fade_out_a)

    audio_filters = [
        f"volume={audio_volume:.3f}",
        f"afade=t=in:st=0:d={fade_in_a:.2f}",
        f"afade=t=out:st={fade_out_start:.2f}:d={fade_out_a:.2f}",
    ]
    af_str = ",".join(audio_filters)

    cmd = [
        "ffmpeg",
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(fps),
        "-i", "-",
        *([] if is_quran_recitation else ["-stream_loop", "-1"]),
        "-ss", f"{max(0.0, audio_start):.3f}",
        "-t", f"{duration:.3f}",
        "-i", str(audio_path),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-af", af_str,
        "-c:v", "libx264",
        "-preset", ffmpeg_preset,
        "-crf", str(crf),
        "-b:v", bitrate,
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        str(output_video_path),
    ]

    log(f"Rendering cinematic {W}x{H} {category_label} Reel ({fps}fps, {duration:.1f}s)...")
    import tempfile
    err_log = tempfile.NamedTemporaryFile(delete=False, suffix=".ffmpeg.log")
    err_log_path = Path(err_log.name)
    err_log.close()
    err_handle = open(err_log_path, "wb")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_handle)
    assert proc.stdin is not None

    mid_frame_idx = min(total_frames - 1, int(min(duration * 0.65, 3.6) * fps))
    preview_saved = False

    cover_path_candidate = output_video_path.with_name(f"{output_video_path.stem}_cover.jpg")
    cover_arr: Optional[np.ndarray] = None
    try:
        from thumbnail_engine import generate_thumbnail
        if not cover_path_candidate.is_file():
            generate_thumbnail(dua, output_path=cover_path_candidate, category_override=category_label)
        with Image.open(cover_path_candidate) as cim:
            cover_arr = np.array(cim.convert("RGB").resize((W, H), Image.Resampling.BILINEAR), dtype=np.uint8)
    except Exception:
        cover_arr = None

    try:
        gold_arr = np.array(palette["gold"], dtype=np.float32)
        gold_dim_u8 = np.array(palette["gold_dim"], dtype=np.uint8)
        gold_u8 = np.array(palette["gold"], dtype=np.uint8)

        for f_idx in range(total_frames):
            t_sec = f_idx / fps
            prog = f_idx / max(1, total_frames - 1)

            # Fast zero-copy parallax pan across oversized background
            ox = int(max_dx * (0.5 + 0.45 * math.sin(prog * math.pi)))
            oy = int(max_dy * (1.0 - prog))
            ox = max(0, min(max_dx, ox))
            oy = max(0, min(max_dy, oy))
            frame = bg_oversized[oy : oy + H, ox : ox + W].copy()

            # Fast bokeh motes directly in NumPy
            for m in range(num_motes):
                mx = int(mote_x0[m] + 18.0 * math.sin(t_sec * 0.8 + mote_phase[m]))
                my = int((mote_y0[m] - mote_speed[m] * t_sec) % (H - 160) + 80)
                ma = (38.0 + 26.0 * math.sin(t_sec * 1.4 + mote_phase[m])) / 255.0
                mr = int(mote_rad[m])
                y_a, y_b = max(0, my - mr), min(H, my + mr)
                x_a, x_b = max(0, mx - mr), min(W, mx + mr)
                patch = frame[y_a:y_b, x_a:x_b].astype(np.float32)
                frame[y_a:y_b, x_a:x_b] = np.clip(patch * (1.0 - ma) + gold_arr * ma, 0, 255).astype(np.uint8)

            _composite_packed(frame, chrome_packed, _alpha_window(t_sec, 0.0, 0.5, duration))

            # Animated gold progress bar along bottom inner border
            bar_x0, bar_x1, bar_y = p + 18, W - p - 18, H - p - 18
            bar_cur = int(bar_x0 + (bar_x1 - bar_x0) * prog)
            if bar_cur > bar_x0:
                frame[bar_y : bar_y + 2, bar_x0:bar_cur] = gold_u8

            # Choreographed text reveals
            a_intro = _alpha_window(t_sec, 0.0, 0.65, duration)
            _composite_packed(frame, intro_packed, a_intro, dy=int((1.0 - _ease_out_cubic(min(1.0, t_sec / 0.65))) * 10))

            if phrase_packed_list:
                # Synchronized phrase-by-phrase Arabic + Transliteration + Translation
                for phr, pk in phrase_packed_list:
                    ps, pe = phr["start"], phr["end"]
                    if ps - 0.15 <= t_sec <= pe + 0.15:
                        fade_in_p = min(1.0, max(0.0, (t_sec - ps + 0.1) / 0.35))
                        fade_out_p = min(1.0, max(0.0, (pe + 0.1 - t_sec) / 0.30))
                        a_phr = min(fade_in_p, fade_out_p)
                        dy_p = int((1.0 - _ease_out_cubic(fade_in_p)) * 12)
                        _composite_packed(frame, pk, a_phr, dy=dy_p)

                # Subtle gold recitation waveform bars above watermark
                num_bars = 28
                bar_span = 392
                bx_start = cx - bar_span // 2
                wy_base = H - 150
                for b in range(num_bars):
                    bh = int(6 + 18 * abs(math.sin(t_sec * 4.2 + b * 0.55) * math.cos(t_sec * 1.9 + b * 0.25)))
                    bx = bx_start + b * 14
                    frame[wy_base - bh : wy_base + bh, bx : bx + 6] = gold_u8
            else:
                a_ar = _alpha_window(t_sec, 0.35, 0.8, duration)
                ar_dy = int((1.0 - _ease_out_cubic(max(0.0, min(1.0, (t_sec - 0.35) / 0.8)))) * 14)
                _composite_packed(frame, ar_packed, a_ar, dy=ar_dy)

                # Animated center-outward divider
                div_prog = _ease_out_cubic(max(0.0, min(1.0, (t_sec - 0.85) / 0.65)))
                a_div = _alpha_window(t_sec, 0.85, 0.4, duration)
                if div_prog > 0.02 and a_div > 0.02 and div_y > 0:
                    half_w = int(140 * div_prog)
                    frame[div_y : div_y + 2, cx - half_w : cx + half_w] = gold_dim_u8
                    frame[div_y - 3 : div_y + 4, cx - 3 : cx + 4] = gold_u8

                a_tr = _alpha_window(t_sec, 1.0, 0.7, duration)
                _composite_packed(frame, t_packed, a_tr, dy=int((1.0 - _ease_out_cubic(max(0.0, min(1.0, (t_sec - 1.0) / 0.7)))) * 8))

                for idx_l, tr_pk in enumerate(tr_line_packed):
                    t_start = 1.45 + idx_l * 0.22
                    a_line = _alpha_window(t_sec, t_start, 0.65, duration)
                    l_dy = int((1.0 - _ease_out_cubic(max(0.0, min(1.0, (t_sec - t_start) / 0.65)))) * 10)
                    _composite_packed(frame, tr_pk, a_line, dy=l_dy)

                src_start = 1.7 + len(tr_line_packed) * 0.18
                _composite_packed(frame, src_packed, _alpha_window(t_sec, src_start, 0.6, duration))

            # Blend category cover onto opening frames (t=0..0.45s) so Instagram's default thumb_offset=0 shows the branded cover
            if cover_arr is not None and t_sec < 0.45:
                cov_a = 1.0 if t_sec <= 0.15 else max(0.0, 1.0 - (t_sec - 0.15) / 0.30)
                if cov_a >= 0.99:
                    frame = cover_arr.copy()
                elif cov_a > 0.01:
                    frame = np.clip(
                        frame.astype(np.float32) * (1.0 - cov_a) + cover_arr.astype(np.float32) * cov_a,
                        0,
                        255,
                    ).astype(np.uint8)

            if f_idx == mid_frame_idx and not preview_saved:
                preview_path.parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(frame, mode="RGB").save(str(preview_path), quality=94)
                preview_saved = True

            try:
                proc.stdin.write(frame.tobytes())
            except (BrokenPipeError, OSError):
                break

        try:
            proc.stdin.close()
        except Exception:
            pass
        ret = proc.wait()
        err_handle.close()
        stderr_text = err_log_path.read_text(encoding="utf-8", errors="ignore") if err_log_path.exists() else ""
        err_log_path.unlink(missing_ok=True)
        if ret != 0:
            raise RuntimeError(f"FFmpeg cinematic encoding failed (code {ret}): {stderr_text[-400:]}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        try:
            err_handle.close()
            err_log_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise
