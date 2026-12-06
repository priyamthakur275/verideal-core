"""SYNTHETIC bilingual (Hindi + English) newspaper-style price-band notice, rendered then degraded to look
like a scanned clipping (slight skew, noise, blur, JPEG artefacts) and embedded as an image-only PDF page.
Invented company and figures; not a real advertisement."""
import io
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

def _pick_fonts() -> tuple[str | None, str | None]:
    candidates = [
        ("/usr/share/fonts/truetype/freefont/FreeSans.ttf", "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"),
        ("/System/Library/Fonts/Kohinoor.ttc", "/System/Library/Fonts/Kohinoor.ttc"),
        (r"C:\Windows\Fonts\Nirmala.ttc", r"C:\Windows\Fonts\Nirmala.ttc"),
    ]
    for reg, bold in candidates:
        if Path(reg).exists() and Path(bold).exists():
            return reg, bold
    return None, None


FONT, FONT_B = _pick_fonts()
LINES = [
    ("सिंथेटिक ऑप्टिक्स लिमिटेड", FONT_B, 46),
    ("परीक्षण हेतु कृत्रिम विज्ञापन", FONT, 30),
    ("मूल्य दायरा: ₹410 से ₹432 प्रति इक्विटी शेयर", FONT_B, 38),
    ("न्यूनतम बोली: 34 इक्विटी शेयर", FONT, 36),
    ("बोली खुलने की तिथि: 15 अक्टूबर 2026", FONT, 34),
    ("SYNTHETIC OPTICS LIMITED", FONT_B, 40),
    ("PRICE BAND: Rs 410 to Rs 432 per Equity Share", FONT_B, 34),
    ("Bid Lot: 34 Equity Shares and in multiples thereof", FONT, 32),
    ("Bid/Offer opens on: October 15, 2026", FONT, 32),
]


def scan_image(seed: int = 7) -> Image.Image:
    if FONT is None or FONT_B is None:
        bundled = Path(__file__).with_name("bilingual_price_band_scan.png")
        if bundled.exists():
            return Image.open(bundled)
        raise FileNotFoundError("No Devanagari+Latin font found and bundled scan PNG missing")
    random.seed(seed)
    img = Image.new("L", (1500, 980), 236)                     # newsprint grey
    d = ImageDraw.Draw(img)
    y = 50
    for text, font, size in LINES:
        f = ImageFont.truetype(font, size, layout_engine=ImageFont.Layout.RAQM)
        d.text((70, y), text, fill=25, font=f)
        y += int(size * 1.9)
    img = img.rotate(0.8, resample=Image.BICUBIC, fillcolor=236)   # skew
    px = img.load()
    for _ in range(9000):                                           # speckle noise
        px[random.randrange(img.width), random.randrange(img.height)] = random.choice((60, 120, 200))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=55)                               # compression artefacts
    return Image.open(io.BytesIO(buf.getvalue()))


def build(path) -> Path:
    path = Path(path)
    img = scan_image()
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=70)
    c = canvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 30, H - 420, width=535, height=350)
    c.showPage()
    c.save()
    return path


if __name__ == "__main__":
    p = build(Path(__file__).with_name("bilingual_price_band_scan.pdf"))
    scan_image().save(Path(__file__).with_name("bilingual_price_band_scan.png"))
    print(p)
