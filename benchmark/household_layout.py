"""Stationery, allocation schedules and claim forms for the household archive."""

from .household import (
    ADVANCES,
    CLAIM,
    DEDUCTIBLE,
    HEATING,
    INSURER,
    LEASE,
    LOSS,
    MANAGER,
    PAYOUT,
    PLUMBER,
    POLICY,
    REPAIR,
    TENANTS,
    balance,
    charges,
    euro,
)
from .stationery import BOLD, GREY, HOME, MONO, OFFICES, REG, H, Page

FLAT = "Beispielanger 17   ·   2. OG links   ·   Wohnung 06"
RISK = "Beispielanger 17, 00000 Hannover"
DAMAGE = "08.11.2026"
BLUE = "#163c69"


def received(p, x, y, date, office):
    """Ink stamp on the filed copy, separate from the issue date."""
    c = p.c
    c.saveState()
    c.translate(x, H - y)
    c.rotate(-6)
    c.setStrokeColor("#925054")
    c.setFillColor("#925054")
    c.setLineWidth(1.35)
    c.rect(0, 0, 114, 42, stroke=1, fill=0)
    c.setLineWidth(0.45)
    c.rect(2, 2, 110, 38, stroke=1, fill=0)
    for label, pos, size, font in [
        ("EINGANG", 29, 9.5, BOLD),
        (date, 16, 11, "Courier-Bold"),
        (office, 6, 6.7, REG),
    ]:
        c.setFont(font, size)
        c.drawCentredString(57, pos, label)
        p.lines.append(label)
    c.restoreState()


def masthead(p):
    p.registration()
    c = p.c
    c.saveState()
    c.translate(62, H - 71)
    c.setLineWidth(4)
    if p.doc.issuer == MANAGER:
        c.setStrokeColor(p.color)
        for x, height in ((0, 27), (10, 34), (20, 24)):
            c.lines([(x, 0, x, height), (x, height, x + 7, height + 4)])
        c.setStrokeColor("#ae8547")
        c.line(30, 0, 30, 28)
        c.restoreState()
        p.text(106, 56, "HOFBOGEN", 21, BOLD, p.color)
        p.text(107, 70, "W O H N B A U    G M B H", 8.3, REG, p.color)
        p.text(542, 63, p.office.tag, 8.8, REG, p.color, right=True)
    else:
        for i, color in enumerate([p.color, "#bb3564"]):
            c.saveState()
            c.translate(346, 14)
            c.scale(1 if i else -1, 1)
            c.setFillColor(color)
            path = c.beginPath()
            path.moveTo(1, 0)
            path.curveTo(16, 29, 34, 20, 18, 5)
            path.lineTo(7, -2)
            path.lineTo(19, -13)
            path.curveTo(22, -24, 6, -20, 1, 0)
            c.drawPath(path, fill=1, stroke=0)
            c.restoreState()
        c.restoreState()
        p.text(437, 57, "Nordfalter", 22, "Times-Bold", p.color)
        p.text(439, 70, "V E R S I C H E R U N G E N", 7.1, REG, p.color)
        p.text(62, 55, "PRIVAT  /  HAUSRAT", 9, BOLD, p.color)
        p.text(62, 70, POLICY, 9.5, MONO)
    p.rule(87, color=p.color, weight=1.2)


def header(p, ref, contact, *, compact=False):
    masthead(p)
    d = p.doc
    if compact:
        p.text(62, 113, d.subject, 14.5, BOLD, p.color, width=389)
        p.text(542, 113, d.date, 10, REG, right=True)
        p.text(62, 133, ref, 9, BOLD)
        p.text(542, 133, contact, 9, REG, right=True)
        p.rule(145)
    else:
        p.address()
        for i, line in enumerate(
            (contact, "post@" + p.office.domain + ".example", "Mo - Do  8.30 bis 16.00 Uhr")
        ):
            p.text(378, 123 + 13 * i, line, 9, BOLD if not i else REG, p.color if not i else GREY)
        p.rule(161, 378, 542)
        for i, (k, v) in enumerate(
            [
                ("Vorgang", ref),
                ("Bearbeitung", "K. Thede" if d.issuer == MANAGER else "M. Finken"),
                ("Datum", d.date),
            ]
        ):
            p.text(378, 178 + i * 15, k, 8.5, REG, GREY)
            p.text(542, 178 + i * 15, v, 9, BOLD, right=True)
        p.text(62, 254, d.subject, 15, BOLD, p.color, width=480)


def band(p, y, title):
    p.rect(62, y, 480, 20, "#e4eceb" if p.doc.issuer == MANAGER else "#eceaf1")
    p.rect(62, y, 3, 20, p.color)
    p.text(72, y + 14, title, 9.7, BOLD, p.color)


def body_text(p, y, body, *, size=10.4, font=REG):
    for para in body.splitlines():
        y = p.para(y, para, size=size, font=font) + 10
    return y


def signed(p, y, name, department):
    p.text(62, y, "Mit freundlichen Grüßen", 10)
    p.signature(64, y + 36, name)
    p.text(62, y + 54, department, 8.8, REG, GREY)


def lease(p, body):
    header(p, LEASE, FLAT, compact=True)
    p.text(62, 170, body, 11, BOLD)
    if p.n == 1:
        band(p, 185, "01    Vertragsparteien")
        for i, (role, party, address) in enumerate(
            [
                ("Vermieterin", MANAGER, "Am Hofbogen 5, 00000 Hannover"),
                ("Mieter", TENANTS, RISK),
            ]
        ):
            p.text(72, 227 + 27 * i, role, 9, REG, GREY)
            p.text(148, 227 + 27 * i, party, 10, BOLD)
            p.text(538, 227 + 27 * i, address, 9, right=True)
        band(p, 277, "02    Beschreibung des Mietobjekts")
        p.para(
            318,
            "Vermietet wird die Wohnung Nr. 06 im zweiten Obergeschoss links des Hauses Beispielanger 17 in Hannover mit einer Wohnfläche von 84,00 m². Die Wohnung umfasst vier Zimmer, Küche, Bad, Flur und einen Balkon. Mitvermietet wird der im Keller mit 06 bezeichnete Abstellraum.",
        )
        p.para(
            384,
            "Der Fahrradraum und der Trockenraum stehen den Hausbewohnern zur gemeinschaftlichen Nutzung zur Verfügung. Ein Stellplatz ist nicht Gegenstand dieses Vertrages.",
        )
        band(p, 420, "03    Mietbeginn und Laufzeit")
        p.para(
            460,
            "Das Mietverhältnis beginnt am 01.08.2022 und läuft auf unbestimmte Zeit. Die Schlüssel werden bei der gemeinsamen Wohnungsübergabe ausgehändigt.",
        )
        band(p, 500, "04    Monatliche Miete")
        p.table(
            536,
            [353, 127],
            [
                ("Zahlungsbestandteil", "Ab Mietbeginn"),
                ("Grundmiete (netto kalt)", "810,00 EUR"),
                ("Vorauszahlung für kalte Betriebskosten", "145,00 EUR"),
                ("Vorauszahlung für Heizung und Warmwasser", "100,00 EUR"),
                ("Monatlich insgesamt", "1.055,00 EUR"),
            ],
            height=22,
            right=(1,),
            summary=True,
        )
        p.para(
            672,
            "Bitte geben Sie bei jeder Zahlung die Mietvertragsnummer MV 017-06 an. Die Vorauszahlungen werden für jedes Kalenderjahr gesondert abgerechnet.",
            size=9.6,
        )
    else:
        for i, (heading, text) in enumerate(
            [
                (
                    "05    Mietsicherheit",
                    "Als Sicherheit vereinbaren die Vertragsparteien eine Kaution in Höhe von 2.430,00 EUR. Die Kaution wird getrennt von den laufenden Mietzahlungen geführt. Für die Einzahlung erhalten die Mieter eine gesonderte Kontomitteilung.",
                ),
                (
                    "06    Umlage der Betriebskosten",
                    "Die Kosten der Müllentsorgung, der Hausreinigung und der allgemeinen Beleuchtung werden nach Wohneinheiten verteilt. Für die übrigen kalten Betriebskosten gilt das Verhältnis der Wohnfläche zur Gesamtwohnfläche. Heiz- und Warmwasserkosten werden gesondert ermittelt.",
                ),
                (
                    "07    Wohnungsübergabe und Instandhaltung",
                    "Bei der Übergabe werden die Zählerstände, die ausgehändigten Schlüssel und erkennbare Mängel gemeinsam in einem Protokoll festgehalten. Schäden an Leitungen und Einrichtungen sind der Hausverwaltung zeitnah mitzuteilen.",
                ),
                (
                    "08    Ergänzende Vereinbarungen",
                    "Die Mieter erhalten die Hausordnung und einen Plan der gemeinschaftlich genutzten Räume. Der Stromliefervertrag für die Wohnung wird durch die Mieter selbst abgeschlossen.",
                ),
            ]
        ):
            band(p, 188 + i * 103, heading)
            p.para(226 + i * 103, text, size=10)
        p.text(62, 613, "Hannover, 18.07.2022", 10)
        for x, name, label in [
            (62, "K. Thede", "Vermieterin"),
            (223, "J. Bergmann", "Mieterin"),
            (392, "T. Bergmann", "Mieter"),
        ]:
            p.signature(x, 660, name)
            p.rule(667, x, x + 132)
            p.text(x, 683, label, 8.5)


def statement(p, body):
    d = p.doc
    year = int(d.subject[-4:])
    original = d.key == "cost24"
    corrected = d.key == "revised24"
    items = charges(year, original)
    cold = sum(amount for _, _, amount in items)
    due = balance(year, original)
    header(p, LEASE, "Betriebskosten" if p.n == 1 else FLAT, compact=p.n == 2)
    if p.n == 1:
        p.text(62, 275, FLAT, 10, BOLD)
        p.text(62, 307, "Sehr geehrte Frau Bergmann, sehr geehrter Herr Bergmann,", 10)
        text = (
            "diese Abrechnung ersetzt die Fassung vom 11.06.2025. Die Kosten der Türreparatur haben wir aus der Position Hauswart herausgenommen."
            if corrected
            else "wir haben die Kosten für Ihre Wohnung für das vergangene Kalenderjahr abgerechnet. Die Aufteilung der einzelnen Positionen finden Sie auf der Rückseite."
        )
        p.para(332, text, size=10)
        band(p, 371, body)
        p.text(72, 407, f"Abrechnungszeitraum   01.01.{year} - 31.12.{year}", 9.3)
        p.text(532, 407, "Nutzungszeit   12 von 12 Monaten", 9.3, right=True)
        p.table(
            423,
            [202, 94, 98, 86],
            [
                ("Kostenart", "Ihr Anteil", "Vorauszahlung", "Saldo"),
                ("Kalte Betriebskosten", euro(cold), "1.740,00 EUR", euro(cold - 174000) + " H"),
                (
                    "Heizung und Warmwasser",
                    euro(HEATING[year]),
                    "1.200,00 EUR",
                    euro(HEATING[year] - 120000) + " S",
                ),
                (
                    "Summe",
                    euro(cold + HEATING[year]),
                    euro(ADVANCES),
                    euro(due) + (" H" if due < 0 else " S"),
                ),
            ],
            height=24,
            right=(1, 2, 3),
            summary=True,
        )
        p.text(542, 534, "S = Nachzahlung     H = Guthaben", 8, REG, GREY, right=True)
        p.text(62, 560, "Ihre Nachzahlung" if due > 0 else "Ihr Guthaben", 13, BOLD, p.color)
        p.text(542, 560, euro(due), 14, BOLD, p.color, right=True)
        p.rule(569, color=p.color, weight=1.2)
        if corrected:
            text = f"Den bereits gezahlten Betrag von {euro(balance(year, True))} haben wir angerechnet. Die Differenz von {euro(REPAIR)} erstatten wir auf Ihr Konto. Bitte überweisen Sie nichts mehr."
        elif due > 0:
            text = f"Bitte überweisen Sie den offenen Betrag bis zum 15.07.{year + 1} unter Angabe von {LEASE} und des Abrechnungsjahrs auf das bekannte Mietkonto."
        else:
            text = "Das Guthaben wird auf Ihr hinterlegtes Konto überwiesen. Sie brauchen die nächste Mietzahlung nicht zu kürzen."
        p.para(595, text, size=10)
        signed(p, 660, "K. Thede", "Mieterservice   /   Betriebskosten")
        p.barcode(435, 678)
        p.text(542, 710, f"BK-{year}-06 / {'02' if corrected else '01'}", 8, MONO, right=True)
    else:
        p.text(62, 172, body, 12, BOLD)
        p.text(
            62,
            195,
            f"01.01.{year} bis 31.12.{year}     /     {366 if year == 2024 else 365} Abrechnungstage",
            9,
        )
        p.text(542, 195, "Objekt 017    ·    Mietkonto 06", 9, right=True)
        p.table(
            215,
            [143, 82, 75, 60, 54, 66],
            [
                ("Position", "Gesamt EUR", "Schlüssel", "Gesamt", "Anteil", "Ihre EUR"),
                *[
                    (
                        label,
                        euro(share * 8)[:-4],
                        key,
                        "672 m²" if key == "Fläche" else "8 WE",
                        "84 m²" if key == "Fläche" else "1 WE",
                        euro(share)[:-4],
                    )
                    for label, key, share in items
                ],
                ("Betriebskosten", euro(cold * 8)[:-4], "", "", "", euro(cold)[:-4]),
            ],
            height=21.5,
            right=(1, 3, 4, 5),
            summary=True,
        )
        p.para(
            473,
            "WE = Wohneinheit. Bei der Verteilung nach Fläche entfallen 84,00 von 672,00 m² auf Ihre Wohnung. Es liegt kein Nutzerwechsel vor. Alle Beträge dieser Tabelle sind in Euro angegeben.",
            size=9,
        )
        band(p, 519, "Heizung und Warmwasser   /   Übernahme aus der Verbrauchsabrechnung")
        p.text(72, 561, "Ihr Kostenanteil Fernwärme einschließlich Warmwasser", 10)
        p.text(532, 561, euro(HEATING[year]), 10, BOLD, right=True)
        p.rule(574)
        p.text(62, 612, "Hinweise zur Abrechnung", 10, BOLD)
        p.para(
            634,
            "Die Belege liegen in unserem Mieterservice am Hofbogen 5 zur Einsicht bereit. Bitte vereinbaren Sie vorab einen Termin und halten Sie die Nummer Ihres Mietvertrags bereit.",
            size=9.5,
        )
        if corrected:
            p.para(
                691,
                "Berichtigung Hauswart: 1.331,52 EUR Reparaturkosten für die Hauseingangstür wurden aus dem Gesamtbetrag entfernt. Die übrigen Positionen sind unverändert.",
                size=9.5,
                font=BOLD,
            )


def rent_change(p, body):
    rent = p.doc.key == "rent"
    header(p, LEASE, "Bestandsverwaltung")
    p.text(62, 275, FLAT, 10, BOLD)
    p.text(62, 315, "Sehr geehrte Frau Bergmann, sehr geehrter Herr Bergmann,")
    p.para(340, body.splitlines()[0])
    old = (81000 if rent else 86400, 14500, 10000)
    new = (86400, 14500, 10000 if rent else 13500)
    labels = ["Nettokaltmiete", "Betriebskosten", "Heizung und Warmwasser"]
    p.table(
        405,
        [246, 117, 117],
        [
            ("Monatliche Zahlungen", "Bisher", "Ab 01.01.2025" if rent else "Ab 01.07.2026"),
            *((label, euro(a), euro(b)) for label, a, b in zip(labels, old, new, strict=True)),
            ("Gesamtmiete", euro(sum(old)), euro(sum(new))),
        ],
        summary=True,
        right=(1, 2),
    )
    p.para(550, body.splitlines()[1])
    signed(p, 620, "K. Thede", "Hofbogen Wohnbau GmbH")
    if rent:
        p.text(288, 622, "Einverstanden, Hannover, 18.09.2024", 9.5)
        p.signature(290, 660, "J. Bergmann")
        p.signature(423, 660, "T. Bergmann")
        p.rule(667, 287, 542)
        p.text(288, 681, "Mietparteien", 8.5)


def private_letter(p, body):
    rent = p.doc.key == "rentLetter"
    sender = p.doc.issuer
    to = MANAGER if rent else INSURER
    p.text(542, 55, sender, 13, "Times-Bold", right=True)
    for i, line in enumerate(HOME):
        p.text(542, 72 + i * 14, line, 11, "Times-Roman", right=True)
    for i, line in enumerate(
        (to, "Betriebskosten" if rent else "Schadenabteilung", OFFICES[to].street, HOME[1])
    ):
        p.text(70, 145 + i * 15, line, 11, "Times-Roman")
    p.text(542, 233, "Hannover, " + p.doc.date, 11, "Times-Roman", right=True)
    if rent:
        received(p, 369, 176, "02.07.2025", "Hofbogen  /  Poststelle")
    p.text(70, 281, p.doc.subject, 14, "Times-Bold")
    p.text(
        70,
        300,
        f"{LEASE}   /   {FLAT}" if rent else f"Schaden {CLAIM}  /  Vertrag {POLICY}",
        11,
        "Times-Bold",
    )
    p.text(70, 349, "Sehr geehrte Damen und Herren,", 12, "Times-Roman")
    y = 380
    for line in body.splitlines():
        y = p.para(y, line, x=70, width=465, size=12, font="Times-Roman", leading=17) + 13
    p.text(70, y + 6, "Mit freundlichen Grüßen", 12, "Times-Roman")
    p.signature(74, y + 50, "J. Bergmann")
    if rent:
        p.signature(247, y + 50, "T. Bergmann")
    p.text(70, y + 72, sender, 11, "Times-Roman")
    if not rent:
        p.text(70, 724, "Anlagen: Arbeitsbericht und Schadenaufstellung", 10, "Times-Italic")
    p.folio()


def policy(p, body):
    header(p, POLICY, "Vertragsservice Hausrat", compact=p.n == 2)
    if p.n == 1:
        band(p, 279, body)
        fields = [
            ("Versicherungsnehmerin", "Julia Bergmann"),
            ("Versicherungsort", RISK),
            ("Wohnung", "Mehrfamilienhaus, 2. OG links, 84 m²"),
            ("Versicherungsbeginn", "01.01.2023, 00:00 Uhr"),
            ("Ablauf der ersten Periode", "31.12.2023, 24:00 Uhr"),
            ("Tarif", "Hausrat Privat 22 / Komfort"),
            ("Versicherungssumme", "65.000,00 EUR zum Neuwert"),
            ("Selbstbeteiligung je Schaden", euro(DEDUCTIBLE)),
        ]
        for i, (label, value) in enumerate(fields):
            y = 321 + i * 21
            p.text(72, y, label, 9.5, REG, GREY)
            p.text(254, y, value, 10, BOLD if i in (0, 6, 7) else REG)
            p.rule(y + 6, 70, 534, "#c8ccce")
        p.table(
            506,
            [175, 155, 150],
            [
                ("Zahlweise", "Zahlungsweg", "Jahresbeitrag brutto"),
                ("jährlich zum 01.01.", "SEPA-Lastschrift", "126,00 EUR"),
            ],
            height=26,
            right=(2,),
        )
        p.para(
            588,
            "Der Vertrag verlängert sich jeweils um ein weiteres Jahr, sofern er nicht beendet wird. Der Beitrag enthält die Versicherungsteuer. Maßgeblich sind die Bedingungen NF-HR 22 und die auf Seite 2 aufgeführten Vereinbarungen.",
            size=9.6,
        )
        signed(p, 668, "M. Finken", "Nordfalter Versicherung AG  /  Vertragsservice")
    else:
        p.text(62, 175, body, 11.5, BOLD)
        p.text(62, 194, "Julia Bergmann   ·   " + RISK, 9.3)
        p.table(
            219,
            [227, 100, 153],
            [
                ("Gefahr / Leistung", "Status", "Höchstbetrag"),
                ("Brand, Blitzschlag, Explosion", "versichert", "65.000,00 EUR"),
                ("Leitungswasser", "versichert", "65.000,00 EUR"),
                ("Einbruchdiebstahl und Raub", "versichert", "65.000,00 EUR"),
                ("Sturm und Hagel", "versichert", "65.000,00 EUR"),
                ("Fahrraddiebstahl außerhalb der Wohnung", "versichert", "2.000,00 EUR"),
                ("Glasbruch", "ohne Einschluss", "-"),
            ],
            right=(2,),
            height=24,
        )
        for i, (name, description) in enumerate(
            [
                (
                    "01   Versicherte Sachen",
                    "Versichert sind die beweglichen Sachen des privaten Haushalts. Hierzu zählen auch Teppiche und frei stehende Möbel. Gebäudebestandteile und Anstriche der Wände gehören nicht zum versicherten Hausrat.",
                ),
                (
                    "02   Leitungswasser",
                    "Versichert sind Schäden durch bestimmungswidrig austretendes Wasser aus Zu- und Ableitungsrohren sowie aus den zugehörigen Schläuchen angeschlossener Haushaltsgeräte.",
                ),
                (
                    "03   Eigenanteil",
                    "Von der Entschädigung ziehen wir je Schadenereignis einmalig 150,00 EUR ab. Mehrere beschädigte Gegenstände aus demselben Ereignis werden gemeinsam abgerechnet.",
                ),
            ]
        ):
            band(p, 422 + i * 104, name)
            p.para(461 + i * 104, description, size=9.8)


def claim_form(p, body):
    header(p, "Schaden-Nr.  " + CLAIM, "Sachschaden Inland", compact=True)

    def field(x, y, width, label, value):
        p.text(x, y, label, 7.8, REG, GREY)
        p.text(x + 4, y + 18, value, 11, "Helvetica-Oblique", BLUE, width=width - 5)
        p.rule(y + 23, x, x + width)

    def option(x, y, label, selected):
        p.c.setStrokeColor(GREY)
        p.c.rect(x, H - y, 10, 10, stroke=1, fill=0)
        if selected:
            p.c.setStrokeColor(BLUE)
            p.c.setLineWidth(1.3)
            p.c.lines(
                [(x - 1, H - y + 2, x + 10, H - y + 11), (x + 1, H - y + 11, x + 10, H - y - 1)]
            )
            p.lines.append("angekreuzt")
        p.text(x + 15, y - 1, label, 9)

    if p.n == 1:
        band(p, 166, "A    Angaben zum Vertrag und Schadenort")
        field(64, 207, 220, "Vorname, Name", "Julia Bergmann")
        field(300, 207, 240, "Versicherungsnummer", POLICY)
        field(64, 252, 476, "Anschrift der betroffenen Wohnung", RISK)
        field(64, 298, 125, "Festgestellt am", "08.11.26")
        field(204, 298, 85, "Uhrzeit", "17:40")
        field(302, 298, 238, "Betroffene Räume", "Küche und Flur")
        band(p, 345, "B    Ursache und Sofortmaßnahmen")
        p.text(64, 385, "Wo ist das Wasser ausgetreten?", 9, BOLD)
        option(64, 412, "Heizung", False)
        option(160, 412, "Abfluss", False)
        option(250, 412, "Zuleitung", False)
        option(360, 412, "noch nicht geklärt", True)
        p.text(64, 446, "Wie haben Sie den Schaden bemerkt und was haben Sie unternommen?", 9, BOLD)
        for i in range(6):
            p.rule(478 + i * 20, 64, 540, "#afb4bf")
        p.para(
            474, body, x=68, width=464, size=11, leading=20, font="Helvetica-Oblique", color=BLUE
        )
        p.text(64, 619, "Wurde ein Fachbetrieb beauftragt?", 9, BOLD)
        option(272, 620, "ja", True)
        option(326, 620, "nein", False)
        field(64, 652, 475, "Name des Betriebs / Termin", "Rohrwerk Lindental, Termin noch offen")
        p.text(
            64,
            719,
            "Bitte auf Blatt 2 die beschädigten Gegenstände einzeln aufführen und unterschreiben.",
            9,
            BOLD,
        )
    else:
        band(p, 168, "C    " + body)
        p.text(62, 211, "Julia Bergmann   /   Schaden vom 08.11.26", 10)
        p.table(
            236,
            [190, 117, 173],
            [
                ("Gegenstand / Leistung", "Anschaffung", "Ersatzpreis laut Beleg"),
                *((item, date, euro(value)) for item, date, value in LOSS),
                ("Gesamt angemeldet", "", euro(sum(row[2] for row in LOSS))),
            ],
            height=30,
            right=(2,),
            summary=True,
        )
        band(p, 414, "D    Unterlagen")
        option(65, 463, "Schadenfotos", True)
        option(222, 463, "Kaufnachweise", True)
        option(390, 463, "Arbeitsbericht", False)
        field(65, 498, 475, "Weitere Anlagen", "Angebot Malerbetrieb, Fotos vom Flur")
        p.para(
            571,
            "Die Angaben beruhen auf meiner Kenntnis des Schadenhergangs. Fehlende Belege reiche ich nach. Die beschädigten Gegenstände stehen zur Besichtigung bereit.",
            size=9.6,
        )
        field(65, 651, 180, "Ort und Datum", "Hannover, 09.11.26")
        p.signature(329, 666, "J. Bergmann")
        p.rule(674, 300, 540)
        p.text(300, 690, "Unterschrift der Versicherungsnehmerin", 8)
        received(p, 165, 735, "10.11.26", "Nordfalter  /  Schaden")


def insurer_letter(p, body):
    premium = p.doc.key.startswith("premium")
    header(
        p,
        POLICY if premium else CLAIM,
        "Beitragsservice" if premium else "Schadenservice Hausrat",
        compact=p.n == 2,
    )
    if p.n == 2:
        p.text(62, 177, body, 12, BOLD)
        p.text(62, 201, f"Julia Bergmann   /   Schaden vom {DAMAGE}   /   {CLAIM}", 9.5)
        p.table(
            230,
            [183, 100, 98, 99],
            [
                ("Schadenposition", "Forderung", "Anerkannt", "Abgezogen"),
                *(
                    (item, euro(value), euro(value if i < 2 else 0), euro(value if i == 2 else 0))
                    for i, (item, _, value) in enumerate(LOSS)
                ),
                (
                    "Summe",
                    euro(sum(row[2] for row in LOSS)),
                    euro(PAYOUT + DEDUCTIBLE),
                    euro(LOSS[2][2]),
                ),
            ],
            right=(1, 2, 3),
            height=27,
            summary=True,
        )
        band(p, 404, "Auszahlungsbetrag")
        for i, (name, value) in enumerate(
            [
                ("Anerkannter Schaden", euro(PAYOUT + DEDUCTIBLE)),
                ("Abzüglich vertraglicher Selbstbeteiligung", "- " + euro(DEDUCTIBLE)),
                ("Überweisung an Julia Bergmann", euro(PAYOUT).replace("EUR", "€")),
            ]
        ):
            y = 453 + i * 32
            p.text(70, y, name, 10.5, BOLD if i == 2 else REG)
            p.text(535, y, value, 11, BOLD, right=True)
            p.rule(y + 9)
        p.para(
            571,
            "Die Malerarbeiten betreffen die Gebäudesubstanz. Diese Position ist im Auszahlungsbetrag nicht enthalten. Die Selbstbeteiligung wurde für alle ersatzfähigen Sachen zusammen nur einmal berücksichtigt.",
            size=10,
        )
        p.text(62, 669, "Verwendungszweck der Überweisung", 9, REG, GREY)
        p.text(62, 689, CLAIM + " Entschädigung Leitungswasser", 10, MONO)
        return
    p.text(
        62,
        277,
        "Versicherungsort: " + RISK
        if premium
        else f"Leitungswasser vom {DAMAGE}    /    Vertrag {POLICY}",
        10,
        BOLD,
    )
    p.text(62, 319, "Sehr geehrte Frau Bergmann,")
    y = body_text(p, 351, body)
    if premium:
        year = int(p.doc.subject[-4:])
        p.table(
            472,
            [211, 149, 120],
            [
                ("Versicherungsperiode", "Beitragsart", "Fälliger Betrag"),
                (
                    f"01.01.{year} - 31.12.{year}",
                    "Jahresbeitrag",
                    "132,00 EUR" if year == 2025 else "145,20 EUR",
                ),
            ],
            height=29,
            right=(2,),
        )
        p.para(
            563,
            "Der Rechnungsbetrag enthält die Versicherungsteuer. Diese Mitteilung ist kein Zahlungsnachweis. Ihre Vertragsnummer ist zugleich die Mandatsreferenz.",
            size=9.4,
        )
    signed(p, max(633, y + 20), "M. Finken", "Nordfalter Versicherung AG")
    if p.doc.key == "settlement":
        p.text(542, 716, "Anlage   /   Entschädigungsberechnung", 9, right=True)


def service(p, body):
    p.rect(62, 38, 42, 40, p.color)
    p.text(67, 68, "R/", 26, "Helvetica-BoldOblique", "white")
    p.text(114, 59, PLUMBER, 21, "Helvetica-BoldOblique", p.color)
    p.text(115, 77, "SANITÄR     HEIZUNG     KUNDENDIENST", 8.5, BOLD)
    p.text(542, 64, "Auftrag   K 6817", 12, MONO, right=True)
    p.rule(94, color=p.color, weight=3)
    p.text(62, 131, p.doc.subject, 16, BOLD)
    p.text(542, 131, p.doc.date, 11, MONO, right=True)
    p.table(
        160,
        [185, 105, 95, 95],
        [
            ("Auftraggeberin", "Monteur", "Beginn", "Ende"),
            ("Julia Bergmann", "M. Friese", "08:15", "09:10"),
        ],
        height=25,
        mono=True,
    )
    p.text(62, 242, "Einsatzort", 9, BOLD)
    p.text(155, 242, RISK + " / 2. OG links", 10, MONO)
    p.rule(254)
    p.text(62, 285, "Störung", 9, BOLD)
    p.text(155, 285, "Wasseraustritt unter der Küchenspüle", 10, MONO)
    p.rule(297)
    p.text(62, 333, "Befund und ausgeführte Arbeiten", 11, BOLD)
    for i in range(8):
        p.rule(365 + 17 * i, color="#b4bdc8")
    p.para(361, body, x=65, width=470, size=10.2, font=MONO, leading=17, color=BLUE)
    p.table(
        520,
        [80, 288, 112],
        [
            ("Pos.", "Material", "Menge"),
            ("01", "Zulaufschlauch 1,50 m", "1 Stk."),
            ("02", "Flachdichtung 3/4 Zoll", "2 Stk."),
        ],
        height=21,
        mono=True,
    )
    p.signature(70, 674, "M. Friese")
    p.signature(337, 674, "J. Bergmann")
    p.rule(682, 62, 267)
    p.rule(682, 324, 542)
    p.text(62, 698, "Monteur", 9)
    p.text(324, 698, "Ausführung bestätigt", 9)


def household_layout(p: Page, body):
    d = p.doc
    if d.issuer == TENANTS or d.key == "appeal":
        return private_letter(p, body)
    if d.issuer == PLUMBER:
        service(p, body)
    elif d.key == "lease":
        lease(p, body)
    elif d.key in {"rent", "advanceRent"}:
        rent_change(p, body)
    elif d.issuer == MANAGER:
        statement(p, body)
    elif d.key == "policy":
        policy(p, body)
    elif d.key == "water":
        claim_form(p, body)
    elif d.issuer == INSURER:
        insurer_letter(p, body)
    else:
        raise ValueError(f"No layout for {d.key}")
    p.footer()
