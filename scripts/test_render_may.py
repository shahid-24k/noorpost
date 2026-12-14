import os
import sys
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import arabic_reshaper
from bidi.algorithm import get_display

W, H = 1080, 1920
cx = W // 2
theme = {
    'bg': (8, 11, 16),
    'gold': (201, 168, 76),
    'gold_dim': (122, 97, 40),
    'white': (232, 228, 217),
    'dim': (122, 135, 153),
}
BG = theme['bg']
GOLD = theme['gold']
GDIM = theme['gold_dim']

img = Image.new('RGB', (W, H), BG)
draw = ImageDraw.Draw(img)

# Radial glow
for r in range(600, 0, -8):
    ratio = (1 - r/600) ** 2
    c = tuple(int(BG[i] + (GOLD[i]-BG[i])*ratio*0.15) for i in range(3))
    draw.ellipse([cx-r, H//3-r//2, cx+r, H//3+r//2], fill=c)

# Double border
p = 40
draw.rectangle([p, p, W-p, H-p], outline=GDIM, width=1)
draw.rectangle([p+14, p+14, W-p-14, H-p-14], outline=GDIM, width=1)

def ornament(draw, cx, y, color, width=220):
    draw.line([(cx-width, y), (cx+width, y)], fill=color, width=1)
    draw.ellipse([cx-5, y-5, cx+5, y+5], fill=color)
    draw.line([(cx-width//2, y-10), (cx+width//2, y-10)], fill=color, width=1)

font_arabic_path = 'assets/fonts/Amiri-Regular.ttf'
font_latin_path = 'assets/fonts/Cinzel-Regular.ttf'
if not Path(font_latin_path).exists():
    font_latin_path = 'assets/fonts/Amiri-Regular.ttf'

font_bismillah = ImageFont.truetype(font_arabic_path, 44)
font_arabic = ImageFont.truetype(font_arabic_path, 54)
font_lg = ImageFont.truetype(font_latin_path, 32)
font_sm = ImageFont.truetype(font_latin_path, 20)

y = 120
bism = get_display(arabic_reshaper.reshape('بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ'))
bbox = draw.textbbox((0, 0), bism, font=font_bismillah)
w = bbox[2] - bbox[0]
draw.text(((W - w)//2, y), bism, font=font_bismillah, fill=GOLD)
y += (bbox[3] - bbox[1]) + 20

ornament(draw, cx, y, GDIM, 300)
y += 30

badge = '— QUR’ANIC DUA —'
bbox = draw.textbbox((0, 0), badge, font=font_sm)
w = bbox[2] - bbox[0]
draw.text(((W - w)//2, y), badge, font=font_sm, fill=GDIM)
y += (bbox[3] - bbox[1]) + 25

ornament(draw, cx, y, GDIM, 200)
y += 35

arabic_text = 'رَبَّنَا آتِنَا فِي الدُّنْيَا حَسَنَةً وَفِي الْآخِرَةِ حَسَنَةً وَقِنَا عَذَابَ النَّارِ'
shaped_ar = get_display(arabic_reshaper.reshape(arabic_text))
bbox = draw.textbbox((0, 0), shaped_ar, font=font_arabic)
w = bbox[2] - bbox[0]
draw.text(((W - w)//2, y), shaped_ar, font=font_arabic, fill=GOLD)
y += (bbox[3] - bbox[1]) + 30

ornament(draw, cx, y, GDIM, 250)
y += 30

trans = "Rabbana atina fid-dunya hasanatan wa fil-akhirati hasanatan wa qina 'adhab an-nar"
for line in textwrap.wrap(trans, width=46):
    bbox = draw.textbbox((0, 0), line, font=font_sm)
    w = bbox[2] - bbox[0]
    draw.text(((W - w)//2, y), line, font=font_sm, fill=theme['dim'])
    y += (bbox[3] - bbox[1]) + 10
y += 20

trans_en = '"Our Lord, grant us good in this world and good in the Hereafter, and protect us from the punishment of the Fire."'
for line in textwrap.wrap(trans_en, width=38):
    bbox = draw.textbbox((0, 0), line, font=font_lg)
    w = bbox[2] - bbox[0]
    draw.text(((W - w)//2, y), line, font=font_lg, fill=theme['white'])
    y += (bbox[3] - bbox[1]) + 16
y += 25

ornament(draw, cx, y, GDIM, 180)
y += 25

source = "Source: Qur'an 2:201"
bbox = draw.textbbox((0, 0), source, font=font_sm)
w = bbox[2] - bbox[0]
draw.text(((W - w)//2, y), source, font=font_sm, fill=GDIM)

wm = "NoorPost · Authentic Islamic Content"
bbox = draw.textbbox((0, 0), wm, font=font_sm)
w = bbox[2] - bbox[0]
draw.text(((W - w)//2, H - 85), wm, font=font_sm, fill=GDIM)

out_dir = Path("output_videos")
out_dir.mkdir(exist_ok=True)
out_file = out_dir / "sample_may_restoration.png"
img.save(str(out_file))
print("SUCCESS: Frame saved to", out_file, "size:", out_file.stat().st_size)
