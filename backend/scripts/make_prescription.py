"""Render a synthetic prescription PNG with known answers (every common
Indian shorthand plus a paracetamol duplicate). Usage: make_prescription.py out.png"""

import sys

from PIL import Image, ImageDraw, ImageFont

LINES = [
    "Dr. A. Rao (fictional)          Date: 20/11/2026",
    "Rx",
    "1. Tab Dolo 650        1-0-1  x 5 days   PC",
    "2. Tab Telma 40        OD   AC   (continue)",
    "3. Tab Crocin 500      TDS  x 3 days",
    "4. Tab Ecosprin 75     HS",
]

img = Image.new("RGB", (1000, 560), (251, 250, 245))
d = ImageDraw.Draw(img)
try:
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Courier New.ttf", 28)
except OSError:
    font = ImageFont.load_default(size=28)
for i, line in enumerate(LINES):
    d.text((50, 50 + i * 78), line, fill=(26, 26, 26), font=font)
img.save(sys.argv[1] if len(sys.argv) > 1 else "prescription.png")
