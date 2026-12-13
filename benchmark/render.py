"""Print to PDF and simulate a paper copy passing through a scanner."""

from io import BytesIO
from random import Random

import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .archive import Document
from .layouts import layout
from .stationery import Page


def paper_scan(page, rng: Random, profile: str):
    scale = {"copy": 2.15, "flatbed": 2.6, "feeder": 2.4, "color": 2.25}[profile]
    bitmap = page.render(scale=scale)
    ink = bitmap.to_pil().convert("RGB" if profile == "color" else "L")
    width, height = ink.size
    if profile == "copy":
        ink = Image.blend(ink, ink.filter(ImageFilter.MinFilter(3)), 0.22)
        ink = ink.filter(ImageFilter.GaussianBlur(0.48))
        ink = ink.point([max(18, min(255, round(1.35 * v - 50))) for v in range(256)])
    else:
        ink = ink.filter(ImageFilter.GaussianBlur(rng.uniform(0.36, 0.63)))
    # Gently uneven illumination across the glass and a dark binding edge.
    light = Image.frombytes("L", (9, 14), bytes(rng.randrange(240, 255) for _ in range(126)))
    paper = light.resize(ink.size, Image.Resampling.BICUBIC)
    edge = rng.randint(10, 36)
    stripe = ImageDraw.Draw(paper)
    for x in range(edge):
        v = round(246 - 115 * (1 - x / edge) ** 3)
        stripe.line((x, 0, x, height), fill=v)
    if profile == "flatbed":
        for y in [height * 0.365, height * 0.635]:
            x = width * 0.021
            radius = scale * 8
            stripe.ellipse(
                (x - radius, y - radius, x + radius, y + radius), fill=66, outline=149, width=3
            )
    if profile != "feeder":
        for pos in (0.353, 0.706):
            y = int(pos * height) + rng.randrange(-6, 7)
            for offset, shade in ((-3, 237), (-2, 227), (-1, 215), (0, 192), (1, 249), (2, 255)):
                stripe.line((0, y + offset, width, y + offset + 3), fill=shade)
    else:
        x = rng.randrange(width // 3, width)
        stripe.line((x, 0, x, height), fill=218, width=2)
    if profile == "color":
        paper = Image.merge(
            "RGB", (paper, paper.point(lambda v: v - 3), paper.point(lambda v: v - 9))
        )
    image = ImageChops.multiply(ink, paper)
    shear = rng.uniform(-0.005, 0.005)
    image = image.transform(
        image.size,
        Image.Transform.AFFINE,
        (1, shear, -height * shear / 2, 0, 1, 0),
        resample=Image.Resampling.BICUBIC,
        fillcolor=(192,) * len(image.getbands()),
    )
    image = image.rotate(
        rng.uniform(-0.95, 0.95),
        Image.Resampling.BICUBIC,
        fillcolor=(rng.randint(124, 219),) * len(image.getbands()),
    )
    # A private RNG keeps the grain reproducible across processes.
    noise = Image.frombytes("L", image.size, rng.randbytes(width * height))
    image = ImageChops.add(
        image,
        noise.point([round((i - 128) * 0.09) + 128 for i in range(256)]).convert(ink.mode),
        offset=-126,
    )
    stream = BytesIO()
    image.save(stream, format="JPEG", quality=rng.randint(66, 84))
    stream.seek(0)
    return stream


def render(doc: Document, seed: str):
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=A4, invariant=True)
    transcript = []
    for n in range(1, len(doc.pages) + 1):
        page = Page(canvas, doc, n)
        layout(page)
        transcript.append("\n".join(page.lines))
        canvas.showPage()
    canvas.save()
    if not doc.scan:
        return stream.getvalue(), transcript, "digital"
    out = BytesIO()
    canvas = Canvas(out, pagesize=A4, invariant=True)
    rng = Random(seed)
    profile = rng.choice(("copy", "feeder", "flatbed", "color"))
    with pdfium.PdfDocument(stream.getvalue()) as source:
        for page in source:
            image = paper_scan(page, rng, profile)
            canvas.drawImage(ImageReader(image), 0, 0, *A4)
            canvas.showPage()
    canvas.save()
    return out.getvalue(), transcript, profile
