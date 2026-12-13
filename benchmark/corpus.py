"""Build a portable archive, a turn schedule and isolated reference records."""

import csv
import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from random import Random

from .archive import Document, documents

SEED = 20261213
FOLLOW_UPS = {"C06", "C13", "T02", "W12", "E02", "E04", "E06", "E14"}


@dataclass(frozen=True)
class Case:
    id: str
    kind: str
    evidence: tuple[str, ...]
    expected: tuple[str, ...]
    question: str


def cases():
    with Path(__file__).with_name("questions.tsv").open(encoding="utf-8", newline="") as stream:
        return [
            Case(
                row["id"],
                row["kind"],
                tuple(row["evidence"].split()),
                tuple(filter(None, row["expected"].split("|"))),
                row["question"],
            )
            for row in csv.DictReader(stream, delimiter="\t")
        ]


def pdf(doc: Document, seed: str) -> bytes:
    import pypdfium2 as pdfium
    from PIL import ImageFilter
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader, simpleSplit
    from reportlab.pdfgen.canvas import Canvas

    width, height = A4
    data = BytesIO()
    canvas = Canvas(data, pagesize=A4, invariant=True)
    colors = ("#17496B", "#21594C", "#874331", "#463B68")
    color = Random(doc.issuer).choice(colors)
    for page, body in enumerate(doc.pages, 1):
        canvas.setFillColor(color)
        canvas.rect(56, height - 65, width - 112, 4, fill=True, stroke=False)
        canvas.setFont("Helvetica-Bold", 16)
        canvas.drawString(56, height - 98, doc.issuer)
        canvas.setFont("Helvetica", 11)
        canvas.drawRightString(width - 56, height - 140, "Hannover, " + doc.date)
        canvas.setFillColor("#1B2531")
        canvas.setFont("Helvetica-Bold", 17)
        canvas.drawString(56, height - 205, doc.subject)
        canvas.setFont("Helvetica", 13)
        y = height - 250
        for line in body.splitlines():
            for part in simpleSplit(line, "Helvetica", 13, width - 112):
                if y < 100:
                    raise ValueError(f"Page overflow: {doc.subject}")
                canvas.drawString(56, y, part)
                y -= 20
            y -= 10
        canvas.setFont("Helvetica", 10)
        canvas.drawRightString(width - 56, 55, f"Seite {page} von {len(doc.pages)}")
        canvas.showPage()
    canvas.save()
    if not doc.scan:
        return data.getvalue()

    rng = Random(seed)
    scan = BytesIO()
    out = Canvas(scan, pagesize=A4, invariant=True)
    with pdfium.PdfDocument(data.getvalue()) as source:
        for page in source:
            bitmap = page.render(scale=2.25)
            image = bitmap.to_pil().convert("L").rotate(rng.uniform(-0.65, 0.65), fillcolor=255)
            image = image.filter(ImageFilter.GaussianBlur(radius=0.45))
            out.drawImage(ImageReader(image), 0, 0, width, height)
            out.showPage()
    out.save()
    return scan.getvalue()


def serialize(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def generate(root: Path, seed: int = SEED):
    docs = documents()
    archive = root / "archive"
    root.mkdir(parents=True, exist_ok=False)
    archive.mkdir()
    schedule = []
    references = {}
    entries = []
    mapping = {}
    for key, doc in docs.items():
        identity = f"{seed}/{key}"
        name = sha256(identity.encode()).hexdigest()[:16]
        mapping[key] = name
        content = pdf(doc, identity)
        (archive / f"{name}.pdf").write_bytes(content)
        entries.append({"id": name, "sha256": sha256(content).hexdigest(), "pages": len(doc.pages)})
    entries.sort(key=lambda d: d["id"])
    for case in cases():
        turn = {
            "id": case.id,
            "question": case.question,
            "account": "member" if case.id == "C02" else "owner",
            "follow_up": case.id in FOLLOW_UPS,
        }
        schedule.append(turn)
        refs = []
        for item in case.evidence:
            key, _, page = item.partition(":")
            refs.append([mapping[key], int(page or 1)])
        references[case.id] = {"expected": case.expected, "kind": case.kind, "evidence": refs}
    reference = {"cases": references, "documents": {mapping[k]: asdict(d) for k, d in docs.items()}}
    labels = serialize(reference)
    (root / "references.json").write_text(labels, encoding="utf-8", newline="\n")
    manifest = {
        "version": 1,
        "seed": seed,
        "documents": entries,
        "turns": schedule,
        "references_sha256": sha256(labels.encode()).hexdigest(),
    }
    (root / "manifest.json").write_text(serialize(manifest), encoding="utf-8", newline="\n")
    (root / "LICENSE.txt").write_text(
        "Bergmann synthetic archive by raydraft, CC BY 4.0\nhttps://creativecommons.org/licenses/by/4.0/\n",
        encoding="utf-8",
    )
