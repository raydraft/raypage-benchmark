"""A4 stationery and print primitives. Positions are points from the top left."""

from dataclasses import dataclass
from hashlib import sha256
from random import Random

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit

from .archive import CLUBS, Document
from .household import INSURER, MANAGER, PLUMBER, TENANTS

W, H = A4
INK = "#1b2125"
GREY = "#505962"
REG = "Helvetica"
BOLD = "Helvetica-Bold"
MONO = "Courier"


@dataclass(frozen=True)
class Office:
    color: str
    street: str
    domain: str
    department: str
    tag: str


OFFICES = {
    MANAGER: Office("#155351", "Am Hofbogen 5", "hofbogen", "Mieterservice", "WOHNEN IN HANNOVER"),
    INSURER: Office("#392e67", "Falterallee 8", "nordfalter", "Privatkunden", "VERSICHERUNGEN"),
    PLUMBER: Office(
        "#125076", "Lindentaler Steg 12", "rohrwerk", "Kundendienst", "SANITÄR + HEIZUNG"
    ),
    TENANTS: Office(INK, "Beispielanger 17", "bergmann", "", ""),
    CLUBS[0]: Office(
        "#146041",
        "Am Lindebogen 19",
        "tsv-linden",
        "Vereinsbüro",
        "TURNEN   /   BALLSPORT   /   LEICHTATHLETIK",
    ),
    CLUBS[1]: Office(
        "#105886",
        "Wellenhöfe 8",
        "schwimmen-h",
        "Mitgliederservice",
        "SCHWIMMEN    ·    WASSERBALL    ·    BREITENSPORT",
    ),
    "Klettergruppe Nordhang": Office(
        "#9B4728", "Am Felsentor 7", "nordhang", "Jugendarbeit", "KLETTERHALLE UND JUGENDGRUPPE"
    ),
    "Steuerbüro Leinebogen": Office(
        "#543957",
        "Leinestieg 22",
        "leinebogen",
        "Steuerberatung",
        "STEUERBERATUNG   |   BUCHFÜHRUNG",
    ),
    "Finanzamt Hannover-Musterbezirk": Office(
        "#212121", "Postfach 00 04 71", "musterbezirk", "Veranlagung", ""
    ),
    "Werkstatt Am Kiesweg": Office(
        "#9A2521",
        "Am Kiesweg 24",
        "kiesweg",
        "Serviceannahme",
        "KAROSSERIE   /   MECHANIK   /   LACK",
    ),
    "Fahrzeugschutz Musterland": Office(
        "#153c63",
        "Musterwall 33",
        "fahrzeugschutz",
        "Schadenservice",
        "VERSICHERUNGSVEREIN AUF GEGENSEITIGKEIT",
    ),
    "Wiesenbank · Kontoauszug": Office(
        "#283867", "Wiesenbogen 8", "wiesenbank", "Privatkunden", ""
    ),
    "Stromversorgung Leinefeld": Office(
        "#045962",
        "Leinefeldring 5",
        "leinefeld",
        "Kundenservice",
        "ENERGIE FÜR HANNOVER UND DIE REGION",
    ),
    "Julia Bergmann": Office(INK, "Beispielanger 17", "bergmann", "", ""),
}
HOME = ("Beispielanger 17", "00000 Hannover")


def recipient(doc):
    if doc.issuer == MANAGER:
        return (TENANTS, *HOME)
    if doc.issuer == INSURER:
        return ("Julia Bergmann", *HOME)
    if doc.key == "cancel":
        return (CLUBS[0], "Mitgliederverwaltung", "Am Lindebogen 19", "00000 Hannover")
    if doc.key.startswith("join"):
        name = doc.pages[0].split("Aufnahme von ")[1].split(" zum")[0]
    elif doc.key in ("trial", "kids", "leon", "news") or doc.key.startswith("debit"):
        name = "Familie Bergmann"
    elif doc.issuer.startswith(("Steuerbüro", "Finanzamt")):
        name = "Thomas und Julia Bergmann"
    elif doc.issuer.startswith("Strom") or doc.key in ("powercredit", "exit", "julia"):
        name = "Julia Bergmann"
    else:
        name = "Thomas Bergmann"
    return (name, *HOME)


class Page:
    def __init__(self, canvas, doc: Document, number: int):
        self.c = canvas
        self.doc = doc
        self.n = number
        self.office = OFFICES[doc.issuer]
        self.color = self.office.color
        self.lines = []
        self.ref = (
            sha256((doc.issuer + doc.date + doc.subject + doc.pages[0]).encode())
            .hexdigest()[:8]
            .upper()
        )

    def text(self, x, y, value, size=10, font=REG, color=INK, *, right=False, width=None):
        length = self.c.stringWidth(value, font, size)
        if right:
            x -= length
        if not (0 <= x and x + length < W and size <= y < H) or (width and length > width):
            raise ValueError(
                f"{self.doc.key} text outside field at {x},{y}: {value!r} ({length:.1f})"
            )
        self.c.setFillColor(color)
        self.c.setFont(font, size)
        self.c.drawString(x, H - y, value)
        self.lines.append(value)

    def para(self, y, value, *, x=62, width=480, size=10.4, font=REG, leading=None, color=INK):
        for line in simpleSplit(value, font, size, width):
            self.text(x, y, line, size, font, color, width=width + 0.1)
            y += leading or size * 1.42
        return y

    def rule(self, y, x=62, end=542, color="#8d979a", weight=0.45):
        self.c.setStrokeColor(color)
        self.c.setLineWidth(weight)
        self.c.line(x, H - y, end, H - y)

    def rect(self, x, y, w, h, color):
        self.c.setFillColor(color)
        self.c.rect(x, H - y - h, w, h, stroke=0, fill=1)

    def table(self, y, widths, rows, *, right=(), height=23, summary=False, mono=False):
        for i, row in enumerate(rows):
            last = summary and i == len(rows) - 1
            if i == 0:
                self.rect(62, y, sum(widths), height, self.color if not mono else "#dedede")
            elif last:
                self.rect(62, y, sum(widths), height, "#e8eeed")
            x = 62
            for j, (w, value) in enumerate(zip(widths, row, strict=True)):
                font = (MONO if mono else REG) + ("-Bold" if last or i == 0 else "")
                self.text(
                    x + w - 6 if j in right else x + 6,
                    y + height / 2 + 3,
                    value,
                    8.6 if mono or i == 0 else 9.4,
                    font,
                    "white" if i == 0 and not mono else INK,
                    right=j in right,
                    width=w - 11,
                )
                x += w
            y += height
            self.rule(y, end=x, weight=0.45 if not last else 1)
        return y

    def registration(self):
        for y in (297, 421, 595):
            self.rule(y, 8, 21 if y != 421 else 26, "#565656")
        self.c.saveState()
        self.c.translate(22, 112)
        self.c.rotate(90)
        self.c.setFont(REG, 6.4)
        self.c.setFillColor(GREY)
        self.c.drawString(0, 0, f"D  {self.ref}    /    {self.n:02d}   {len(self.doc.pages):02d}")
        self.c.restoreState()

    def mark(self, x, y):
        c = self.c
        c.saveState()
        c.translate(x, H - y)
        c.setFillColor(self.color)
        c.setStrokeColor(self.color)
        domain = self.office.domain
        if domain == "tsv-linden":
            c.circle(0, 0, 24, fill=0, stroke=1)
            c.circle(0, 0, 21, fill=1, stroke=0)
            c.setFillColor("white")
            c.setFont("Helvetica-BoldOblique", 16)
            c.drawCentredString(0, -3, "TSV")
            c.setFont(BOLD, 6)
            c.drawCentredString(0, -12, "L I N D E N")
        elif domain == "schwimmen-h":
            c.circle(6, 13, 5, fill=1, stroke=0)
            c.setLineWidth(4)
            for i in [3, -6, -15]:
                c.bezier(-24, i - 2, -10, i + 12, 2, i - 12, 24, i + 3)
        elif domain == "kiesweg":
            c.skew(0, 17)
            for a in range(3):
                c.rect(-22 + a * 14, -15, 10, 30, fill=1, stroke=0)
        elif domain == "leinefeld":
            c.setLineWidth(5)
            for n in (0, 10, 20):
                c.bezier(-21 + n, -19, -25 + n, 12, 2 + n, -12, 1 + n, 19)
        elif domain == "wiesenbank":
            c.setLineWidth(7)
            c.lines([(-23, 15, -13, -15), (-13, -15, 0, 12), (0, 12, 13, -15), (13, -15, 23, 15)])
        elif domain == "nordhang":
            c.setLineWidth(4)
            c.lines([(-24, -15, 0, 19), (0, 19, 24, -15), (-10, -15, 10, 9)])
        elif domain == "fahrzeugschutz":
            c.setLineWidth(4)
            c.bezier(-18, 17, -18, -10, -14, -13, 0, -21)
            c.bezier(18, 17, 18, -10, 14, -13, 0, -21)
            c.lines([(-20, 17, 20, 17), (-9, 0, -2, -6), (-2, -6, 9, 9)])
        else:
            c.rotate(45)
            c.rect(-15, -15, 30, 30, fill=1, stroke=0)
            c.setFillColor("white")
            c.rect(-10, -10, 20, 20, fill=1, stroke=0)
            c.setFillColor(self.color)
            c.rect(-5, -5, 10, 10, fill=1, stroke=0)
        c.restoreState()

    def letterhead(self):
        o = self.office
        self.registration()
        if o.domain == "kiesweg":
            self.mark(88, 55)
            self.text(121, 59, self.doc.issuer, 22, "Helvetica-BoldOblique")
            self.text(122, 76, o.tag, 7.6, BOLD, self.color)
            self.rect(403, 34, 139, 39, INK)
            self.text(419, 58, "KFZ-MEISTERBETRIEB", 9.1, BOLD, "white")
            self.rule(90, color=self.color, weight=2.8)
        elif o.domain == "leinebogen":
            self.mark(515, 55)
            self.text(475, 57, self.doc.issuer, 23, "Times-Bold", self.color, right=True)
            self.text(475, 74, o.tag, 7.2, REG, self.color, right=True)
            self.rule(90, color=self.color)
        elif o.domain == "tsv-linden":
            self.mark(514, 59)
            self.text(476, 58, self.doc.issuer, 21, "Times-Bold", self.color, right=True)
            self.text(476, 73, o.tag, 7, REG, self.color, right=True)
        else:
            self.mark(87, 58)
            self.text(125, 58, self.doc.issuer, 21, BOLD, self.color)
            self.text(126, 75, o.tag, 7.6, REG, GREY)
            if o.domain == "leinefeld":
                self.rect(501, 0, 41, 81, self.color)
                self.rect(501, 81, 41, 6, "#9fbd40")
        self.address()
        self.text(377, 130, o.department, 10, BOLD, self.color)
        self.text(377, 145, f"post@{o.domain}.example", 8.6)
        hours = {
            "kiesweg": "Mo - Fr    07:30 - 17:00 Uhr",
            "tsv-linden": "Mi    16:00 - 18:00 Uhr",
            "schwimmen-h": "Di und Do    17:00 - 19:00 Uhr",
            "leinefeld": "Mo - Fr    08:00 - 18:00 Uhr",
            "nordhang": "Sa    10:00 - 16:00 Uhr",
        }
        self.text(377, 158, hours.get(o.domain, "Mo - Fr    09:00 - 15:00 Uhr"), 8.4)
        self.rule(173, 377)
        self.text(377, 190, "Zeichen", 8.7, REG, GREY)
        self.text(542, 190, self.ref, 9.3, BOLD, right=True)
        self.text(377, 205, "Datum", 8.7, REG, GREY)
        self.text(542, 205, self.doc.date, 9.3, BOLD, right=True)
        self.text(62, 258, self.doc.subject, 16, BOLD, self.color, width=480)

    def address(self):
        self.text(
            62,
            139,
            f"{self.doc.issuer}   ·   {self.office.street}   ·   00000 Hannover",
            7.1,
            REG,
            GREY,
            width=300,
        )
        self.rule(143, 62, 325)
        for i, line in enumerate(recipient(self.doc)):
            self.text(62, 174 + 14 * i, line, 11)

    def signature(self, x, y, name):
        self.lines.append(name)
        self.c.saveState()
        self.c.translate(x, H - y)
        self.c.rotate(5)
        self.c.setFont("Times-Italic", 16)
        self.c.setFillColor("#1a3e6e")
        self.c.drawString(0, 0, name)
        self.c.setStrokeColor("#1a3e6e")
        self.c.setLineWidth(0.9)
        self.c.bezier(-5, 0, 52, 19, -9, -21, 112, 4)
        self.c.restoreState()

    def footer(self):
        o = self.office
        self.rule(758, color=self.color, weight=1)
        imprint = {
            "kiesweg": ("Inhaber: R. Heuer", "Kfz-Meisterbetrieb", "USt-IdNr. DE000000000"),
            "leinefeld": ("Sitz der Gesellschaft", "Amtsgericht Hannover", "HRB 000000"),
            "wiesenbank": ("Bankleitzahl 000 000 00", "BIC MUSTDE00XXX", "Sitz: Hannover"),
            "tsv-linden": ("Vereinsregister Hannover", "VR 00001", "Vorstand: S. Hagedorn"),
            "schwimmen-h": ("Vereinsregister Hannover", "VR 00002", "Vorstand: M. Lüders"),
            "leinebogen": ("Kanzleileitung", "A. Rehberg", "Steuerberaterin"),
        }
        for x, lines in [
            (62, (self.doc.issuer, o.street, "00000 Hannover")),
            (250, ("Kontakt", f"post@{o.domain}.example", f"www.{o.domain}.example")),
            (
                420,
                imprint.get(
                    o.domain,
                    ("Schriftverkehr", "Bei Rückfragen bitte", f"Zeichen {self.ref} angeben."),
                ),
            ),
        ]:
            for i, line in enumerate(lines):
                self.text(x, 773 + i * 10, line, 7.3, BOLD if not i else REG, GREY)
        self.folio()

    def folio(self):
        self.text(62, 817, "Muster  ·  Fiktive Angaben", 6.4, REG, GREY)
        self.text(542, 817, f"Seite {self.n} von {len(self.doc.pages)}", 7.4, REG, GREY, right=True)

    def barcode(self, x, y):
        rng = Random(self.ref)
        for _ in range(40):
            w = rng.choice((0.6, 1.1, 1.8))
            self.rect(x, y, w, 17, INK)
            x += w + rng.choice((0.7, 1, 1.4))
