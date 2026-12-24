"""
thumbnail_engine.py — Category-based 1080x1920 Reel Cover & Brand Asset Engine for @strive_for_jannah7.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

import config
from video_generator import get_font, measure, resolve_font_path, shape_arabic

BRAND_PALETTE = {
    "charcoal": (14, 18, 22),
    "emerald": (10, 34, 26),
    "gold": (205, 170, 82),
    "gold_soft": (136, 108, 48),
    "ivory": (240, 235, 222),
    "muted": (152, 162, 172),
}

CATEGORY_STYLES: Dict[str, Dict[str, Any]] = {
    "DU'A": {
        "label": "DU'A",
        "arabic_tag": "دُعَاء",
        "bg_top": (10, 28, 24),
        "bg_bottom": (8, 12, 16),
        "accent": (208, 174, 86),
        "accent_dim": (118, 96, 44),
        "text": (242, 237, 224),
        "sub": (166, 182, 176),
        "frame": "arch",
    },
    "QUR'AN": {
        "label": "QUR'AN",
        "arabic_tag": "الْقُرْآنُ الْكَرِيمُ",
        "bg_top": (14, 16, 22),
        "bg_bottom": (7, 9, 13),
        "accent": (214, 178, 84),
        "accent_dim": (128, 102, 42),
        "text": (244, 238, 222),
        "sub": (176, 168, 148),
        "frame": "manuscript",
    },
    "HADITH": {
        "label": "HADITH",
        "arabic_tag": "حَدِيثٌ نَبَوِيٌّ",
        "bg_top": (9, 32, 24),
        "bg_bottom": (10, 14, 14),
        "accent": (204, 168, 80),
        "accent_dim": (112, 94, 42),
        "text": (240, 236, 224),
        "sub": (158, 176, 166),
        "frame": "double_border",
    },
    "SUNNAH": {
        "label": "SUNNAH",
        "arabic_tag": "السُّنَّةُ النَّبَوِيَّةُ",
        "bg_top": (16, 26, 24),
        "bg_bottom": (10, 14, 16),
        "accent": (196, 168, 92),
        "accent_dim": (110, 94, 52),
        "text": (242, 238, 228),
        "sub": (164, 174, 170),
        "frame": "minimal_rule",
    },
    "DHIKR": {
        "label": "DHIKR",
        "arabic_tag": "ذِكْرُ اللَّهِ",
        "bg_top": (12, 20, 24),
        "bg_bottom": (8, 11, 15),
        "accent": (198, 172, 98),
        "accent_dim": (104, 92, 54),
        "text": (238, 236, 228),
        "sub": (152, 166, 174),
        "frame": "halo",
    },
    "NASHEED": {
        "label": "NASHEED",
        "arabic_tag": "نَشِيد",
        "bg_top": (14, 24, 34),
        "bg_bottom": (8, 12, 18),
        "accent": (210, 176, 94),
        "accent_dim": (112, 96, 52),
        "text": (242, 238, 228),
        "sub": (162, 174, 188),
        "frame": "horizon",
    },
    "ASMA-UL-HUSNA": {
        "label": "ASMA-UL-HUSNA",
        "arabic_tag": "أَسْمَاءُ اللَّهِ الْحُسْنَى",
        "bg_top": (18, 16, 22),
        "bg_bottom": (8, 9, 13),
        "accent": (218, 182, 86),
        "accent_dim": (132, 104, 44),
        "text": (246, 240, 226),
        "sub": (180, 168, 146),
        "frame": "medallion",
    },
    "SEERAH": {
        "label": "SEERAH",
        "arabic_tag": "السِّيرَةُ النَّبَوِيَّةُ",
        "bg_top": (22, 20, 18),
        "bg_bottom": (10, 10, 12),
        "accent": (206, 170, 86),
        "accent_dim": (118, 96, 46),
        "text": (242, 236, 222),
        "sub": (176, 166, 150),
        "frame": "arch",
    },
    "ISLAMIC REMINDER": {
        "label": "ISLAMIC REMINDER",
        "arabic_tag": "تَذْكِرَة",
        "bg_top": (14, 18, 22),
        "bg_bottom": (7, 9, 12),
        "accent": (208, 172, 82),
        "accent_dim": (116, 94, 44),
        "text": (244, 240, 230),
        "sub": (162, 170, 178),
        "frame": "minimal_rule",
    },
    "QURAN RECITATION": {
        "label": "QURAN RECITATION",
        "arabic_tag": "تِلَاوَةٌ خَاشِعَة",
        "bg_top": (10, 26, 22),
        "bg_bottom": (6, 10, 14),
        "accent": (212, 178, 86),
        "accent_dim": (120, 98, 44),
        "text": (242, 238, 226),
        "sub": (160, 178, 172),
        "frame": "horizon",
    },
}

ALL_THUMBNAIL_CATEGORIES = list(CATEGORY_STYLES.keys())


def detect_thumbnail_category(content: Dict[str, Any]) -> str:
    """Map a NoorPost content record to one of the 10 canonical thumbnail categories."""
    cat = str(content.get("category", "")).lower().strip()
    ctype = str(content.get("type", "")).lower().strip()
    src = str(content.get("source", "")).lower().strip()

    if cat == "asma_ul_husna" or "asma" in ctype:
        return "ASMA-UL-HUSNA"
    if cat == "seerah" or "seerah" in ctype:
        return "SEERAH"
    if cat == "nasheed" or "nasheed" in ctype:
        return "NASHEED"
    if cat == "sunnah" or "sunnah lesson" in ctype:
        return "SUNNAH"
    if cat == "quran_recitation" or "recitation" in ctype:
        return "QURAN RECITATION"
    if cat == "quranic_verses" or "qur'anic verse" in ctype:
        return "QUR'AN"
    if "dua" in cat or "adhkar" in cat or "forgiveness" in cat or "dua" in ctype:
        return "DU'A"
    if cat == "remembrance_dhikr" or "dhikr" in ctype:
        return "DHIKR"
    if cat == "prophetic_hadith" or "bukhari" in src or "muslim" in src or "hadith" in ctype:
        return "HADITH"
    if "qur'an" in src or "quran" in src:
        return "QUR'AN"
    return "ISLAMIC REMINDER"


def generate_thumbnail_title(content: Dict[str, Any], category_label: Optional[str] = None) -> str:
    """Generate a concise 2-6 word headline suitable for small Instagram grid previews."""
    explicit = str(content.get("suggested_thumbnail_title") or content.get("title") or "").strip()
    if explicit:
        words = explicit.split()
        return " ".join(words[:6])

    trans = str(content.get("translation", "")).strip()
    src = str(content.get("source", "")).strip()
    cat = category_label or detect_thumbnail_category(content)

    quran_ref_titles = [
        ("2:255", "Ayat al-Kursi"),
        ("1:1", "Surah Al-Fatihah"),
        ("2:286", "No Burden Beyond Capacity"),
        ("2:186", "Allah Is Near"),
        ("2:152", "Remember Allah Always"),
        ("2:153", "Seek Help in Patience"),
        ("13:28", "Hearts Find Peace"),
        ("39:53", "Never Despair of Mercy"),
        ("94:5", "With Hardship Comes Ease"),
        ("94:6", "With Hardship Comes Ease"),
        ("112:1", "Surah Al-Ikhlas"),
    ]
    for ref_key, ref_title in quran_ref_titles:
        if ref_key in src:
            return ref_title

    if cat in ("QUR'AN", "QURAN RECITATION") and src:
        return src.split("—")[0].strip()

    keyword_titles = [
        ("intentions", "Actions Follow Intentions"),
        ("five pillars", "Five Pillars of Islam"),
        ("honesty", "Trust & Honesty"),
        ("forgive", "Seeking Allah's Mercy"),
        ("mercy", "Boundless Mercy of Allah"),
        ("patience", "Power of Sabr"),
        ("patient", "Power of Sabr"),
        ("ease", "Ease After Hardship"),
        ("hardship", "Ease After Hardship"),
        ("remember me", "Remember Allah Always"),
        ("trust in allah", "Tawakkul in Allah"),
        ("sufficient", "Allah Is Sufficient"),
        ("worry", "Refuge From Worry"),
        ("good in this world", "Good in Both Worlds"),
        ("need of whatever good", "Dua of Prophet Musa"),
        ("hearts", "Peace in Remembrance"),
        ("thank", "Gratitude Increases Blessings"),
        ("grateful", "Gratitude Increases Blessings"),
        ("knowledge", "Increase Me in Knowledge"),
        ("guidance", "Ask Allah for Guidance"),
        ("paradise", "Asking for Al-Jannah"),
        ("morning", "Morning Protection Dua"),
        ("evening", "Evening Protection Dua"),
    ]
    lower_t = trans.lower()
    for kw, headline in keyword_titles:
        if kw in lower_t:
            return headline

    if cat == "QUR'AN" or cat == "QURAN RECITATION":
        return src.split("—")[0].strip() or "Words of the Qur'an"
    if cat == "HADITH":
        return src.split("—")[0].strip() or "Prophetic Wisdom"
    if cat == "DU'A":
        return "Authentic Prophetic Du'a"
    if cat == "DHIKR":
        return "Words Heavy on Scales"
    if cat == "ASMA-UL-HUSNA":
        return "Names of Allah"
    if cat == "SEERAH":
        return "Light of the Seerah"
    if cat == "SUNNAH":
        return "Way of the Sunnah"
    if cat == "NASHEED":
        return "Reflective Islamic Nasheed"
    return "Pause & Reflect Today"


def _draw_gradient_bg(img: Image.Image, top_rgb: Tuple[int, int, int], bot_rgb: Tuple[int, int, int], accent: Tuple[int, int, int]) -> None:
    """Render a smooth vertical gradient with a soft radial golden glow (no banding)."""
    import numpy as np

    W, H = img.size
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None, None]
    top_arr = np.array(top_rgb, dtype=np.float32).reshape(1, 1, 3)
    bot_arr = np.array(bot_rgb, dtype=np.float32).reshape(1, 1, 3)
    arr = top_arr * (1.0 - yy) + bot_arr * yy

    y_grid = np.linspace(0, H - 1, H, dtype=np.float32)[:, None]
    x_grid = np.linspace(0, W - 1, W, dtype=np.float32)[None, :]
    dx = (x_grid - W * 0.5) / (W * 0.48)
    dy = (y_grid - H * 0.44) / (H * 0.30)
    dist2 = dx * dx + dy * dy
    glow = np.exp(-dist2 * 1.65)[:, :, None] * 0.16
    acc_arr = np.array(accent, dtype=np.float32).reshape(1, 1, 3)
    arr = np.clip(arr * (1.0 - glow) + acc_arr * glow, 0, 255).astype(np.uint8)
    img.paste(Image.fromarray(arr, mode="RGB"))


def _draw_frame_motif(draw: ImageDraw.ImageDraw, W: int, H: int, style: Dict[str, Any]) -> None:
    dim = style["accent_dim"]
    accent = style["accent"]
    cx, cy = W // 2, int(H * 0.46)
    p = 44
    draw.rectangle([p, p, W - p, H - p], outline=dim, width=2)
    draw.rectangle([p + 14, p + 14, W - p - 14, H - p - 14], outline=dim, width=1)

    # Subtle 8-point Islamic geometric star mandala in background
    for rot in (0.0, math.pi / 4.0):
        pts = []
        for k in range(4):
            ang = rot + k * (math.pi / 2.0)
            pts.append((cx + 340 * math.cos(ang), cy + 340 * math.sin(ang)))
        draw.polygon(pts, outline=tuple(max(0, c // 3) for c in dim))
    draw.ellipse([cx - 240, cy - 240, cx + 240, cy + 240], outline=tuple(max(0, c // 3) for c in dim), width=1)

    motif = style.get("frame", "double_border")
    if motif == "arch":
        draw.arc([140, 320, W - 140, 820], start=180, end=360, fill=dim, width=2)
        draw.line([(140, 570), (140, 1480)], fill=dim, width=1)
        draw.line([(W - 140, 570), (W - 140, 1480)], fill=dim, width=1)
    elif motif == "medallion":
        for r in (360, 380):
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=dim, width=1)
    elif motif == "manuscript":
        for corner_x, corner_y in [(p + 28, p + 28), (W - p - 28, p + 28), (p + 28, H - p - 28), (W - p - 28, H - p - 28)]:
            pts = []
            for k in range(8):
                ang = k * math.pi / 4
                rad = 18 if k % 2 == 0 else 8
                pts.append((corner_x + rad * math.cos(ang), corner_y + rad * math.sin(ang)))
            draw.polygon(pts, outline=accent)
    elif motif == "horizon":
        draw.line([(180, 1430), (W - 180, 1430)], fill=dim, width=1)
        draw.ellipse([cx - 5, 1425, cx + 5, 1435], fill=accent)


def _wrap_title(text: str, font: ImageFont.ImageFont, max_w: int, draw: ImageDraw.ImageDraw) -> List[str]:
    words = text.strip().split()
    lines: List[str] = []
    cur: List[str] = []
    for w in words:
        cand = " ".join(cur + [w])
        cw, _ = measure(draw, cand, font)
        if cw <= max_w or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


def generate_thumbnail(
    content: Dict[str, Any],
    output_path: Optional[str | Path] = None,
    category_override: Optional[str] = None,
    title_override: Optional[str] = None,
) -> Path:
    """Render a 1080x1920 category-branded Reel cover safe for Instagram's 4:5 grid crop."""
    from video_generator import wrap_and_shape_arabic

    W, H = 1080, 1920
    cx = W // 2
    cat_label = (category_override or detect_thumbnail_category(content)).upper()
    style = CATEGORY_STYLES.get(cat_label, CATEGORY_STYLES["ISLAMIC REMINDER"])
    title = title_override or generate_thumbnail_title(content, cat_label)
    source = str(content.get("source", "")).strip()
    arabic_raw = str(content.get("arabic", "")).strip()
    translation_raw = str(content.get("translation", "")).strip()

    img = Image.new("RGB", (W, H), style["bg_bottom"])
    _draw_gradient_bg(img, style["bg_top"], style["bg_bottom"], style["accent"])
    draw = ImageDraw.Draw(img)
    _draw_frame_motif(draw, W, H, style)

    font_ar_path = resolve_font_path()
    font_lat_path = getattr(config, "FONT_LATIN", str(config.FONTS_DIR / "NotoSans-VariableFont_wdth,wght.ttf"))
    if not Path(font_lat_path).exists():
        font_lat_path = font_ar_path

    f_ar_tag = get_font(font_ar_path, 46)
    f_badge = get_font(font_lat_path, 26)
    f_title = get_font(font_lat_path, 76)
    f_ar_body = get_font(font_ar_path, 52)
    f_hook = get_font(font_lat_path, 32)
    f_src = get_font(font_lat_path, 26)
    f_brand = get_font(font_lat_path, 24)

    # Central 4:5 safe area (y = 330 .. 1540)
    y = 370

    ar_tag = shape_arabic(style["arabic_tag"])
    w_ar, h_ar = measure(draw, ar_tag, f_ar_tag)
    draw.text((cx - w_ar // 2, y), ar_tag, font=f_ar_tag, fill=style["accent"])
    y += h_ar + 28

    badge_text = f"  {style['label']}  "
    w_b, h_b = measure(draw, badge_text, f_badge)
    pill_pad_x, pill_pad_y = 24, 11
    draw.rounded_rectangle(
        [cx - w_b // 2 - pill_pad_x, y - pill_pad_y, cx + w_b // 2 + pill_pad_x, y + h_b + pill_pad_y],
        radius=22,
        fill=tuple(min(255, int(c * 0.22)) for c in style["accent"]),
        outline=style["accent"],
        width=2,
    )
    draw.text((cx - w_b // 2, y), badge_text, font=f_badge, fill=style["accent"])
    y += h_b + 54

    title_lines = _wrap_title(title, f_title, W - 180, draw)
    for line in title_lines[:2]:
        wl, hl = measure(draw, line, f_title)
        draw.text((cx - wl // 2 + 2, y + 3), line, font=f_title, fill=(0, 0, 0))
        draw.text((cx - wl // 2, y), line, font=f_title, fill=style["text"])
        y += hl + 18

    y += 22
    draw.line([(cx - 160, y), (cx + 160, y)], fill=style["accent_dim"], width=2)
    draw.ellipse([cx - 5, y - 5, cx + 5, y + 5], fill=style["accent"])
    y += 38

    # Featured Arabic snippet (first clause/sentence up to 2 lines)
    if arabic_raw:
        ar_snippet = re.split(r"[ۚۗۖۛۙ۔\n]", arabic_raw)[0].strip() or arabic_raw
        ar_lines = wrap_and_shape_arabic(ar_snippet, f_ar_body, W - 180, draw)[:2]
        for line in ar_lines:
            wl, hl = measure(draw, line, f_ar_body)
            draw.text((cx - wl // 2 + 2, y + 2), line, font=f_ar_body, fill=(0, 0, 0))
            draw.text((cx - wl // 2, y), line, font=f_ar_body, fill=style["accent"])
            y += hl + 14
        y += 22

    # Featured English hook/meaning snippet (up to 2 lines)
    if translation_raw:
        hook_words = translation_raw.split()
        hook_text = " ".join(hook_words[:16]) + ("..." if len(hook_words) > 16 else "")
        hook_lines = _wrap_title(f'“{hook_text}”', f_hook, W - 200, draw)[:2]
        for line in hook_lines:
            wl, hl = measure(draw, line, f_hook)
            draw.text((cx - wl // 2, y), line, font=f_hook, fill=style["text"])
            y += hl + 12
        y += 24

    if source:
        src_clean = source[:54]
        ws, _ = measure(draw, src_clean, f_src)
        draw.text((cx - ws // 2, min(y, 1380)), src_clean, font=f_src, fill=style["sub"])

    wm = "NoorPost · @strive_for_jannah7"
    wwm, _ = measure(draw, wm, f_brand)
    draw.text((cx - wwm // 2, 1480), wm, font=f_brand, fill=style["accent_dim"])

    out = Path(output_path) if output_path else (config.PREVIEWS_DIR / "cover.jpg")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out), quality=95)
    return out


def validate_thumbnail(cover_path: str | Path) -> Tuple[bool, str, Dict[str, Any]]:
    p = Path(cover_path)
    if not p.is_file():
        return False, f"Thumbnail not found: {p}", {}
    size = p.stat().st_size
    if size < 10_000:
        return False, f"Thumbnail file too small ({size} bytes): {p}", {}
    with Image.open(p) as im:
        w, h = im.size
        mode = im.mode
    if (w, h) != (1080, 1920):
        return False, f"Invalid thumbnail dimensions {w}x{h} (expected 1080x1920)", {}
    return True, "Thumbnail valid", {"width": w, "height": h, "mode": mode, "size_bytes": size}


def generate_grid_crop_preview(cover_path: str | Path, output_path: str | Path) -> Path:
    """Create a 1080x1350 (4:5) center crop preview matching Instagram's profile grid."""
    with Image.open(cover_path) as im:
        w, h = im.size
        top = max(0, (h - 1350) // 2)
        cropped = im.crop((0, top, w, top + 1350))
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(str(out), quality=92)
        return out


def generate_contact_sheet(cover_paths: List[Path], output_path: Path, cols: int = 5) -> Path:
    """Assemble category covers into a single overview contact sheet."""
    thumb_w, thumb_h = 360, 640
    pad = 24
    rows = max(1, math.ceil(len(cover_paths) / cols))
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * pad, rows * thumb_h + (rows + 1) * pad), (10, 12, 16))
    for idx, cp in enumerate(cover_paths):
        r, c = divmod(idx, cols)
        with Image.open(cp) as im:
            resized = im.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            sheet.paste(resized, (pad + c * (thumb_w + pad), pad + r * (thumb_h + pad)))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(output_path), quality=92)
    return output_path


def generate_highlight_cover(label: str, output_path: str | Path) -> Path:
    """Generate a 1080x1080 circular-safe Instagram Story Highlight cover."""
    W = 1080
    cx = W // 2
    style = CATEGORY_STYLES.get(label.upper(), CATEGORY_STYLES["DU'A"])
    img = Image.new("RGB", (W, W), style["bg_bottom"])
    _draw_gradient_bg(img, style["bg_top"], style["bg_bottom"], style["accent"])
    draw = ImageDraw.Draw(img)
    for r in (420, 404):
        draw.ellipse([cx - r, cx - r, cx + r, cx + r], outline=style["accent"], width=3 if r == 420 else 1)

    font_ar_path = resolve_font_path()
    font_lat_path = getattr(config, "FONT_LATIN", str(config.FONTS_DIR / "NotoSans-VariableFont_wdth,wght.ttf"))
    if not Path(font_lat_path).exists():
        font_lat_path = font_ar_path

    f_ar = get_font(font_ar_path, 76)
    f_lbl = get_font(font_lat_path, 46)
    ar_text = shape_arabic(style["arabic_tag"])
    war, har = measure(draw, ar_text, f_ar)
    draw.text((cx - war // 2, cx - har - 12), ar_text, font=f_ar, fill=style["accent"])

    wl, _ = measure(draw, style["label"], f_lbl)
    draw.text((cx - wl // 2, cx + 32), style["label"], font=f_lbl, fill=style["text"])

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out), quality=95)
    return out
