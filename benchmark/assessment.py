"""Fictional German tax-office print forms. Values are fixtures, not a tax calculator."""

from decimal import Decimal

from .stationery import INK, MONO, Page

BOLD = "Courier-Bold"
FILE_NUMBER = "00/000/00001"


def euros(value):
    return f"{value:,.2f}".translate(str.maketrans(",.", ".,"))


def paragraph(p, y, text):
    return p.para(y, text, size=9.6, leading=11.4, font=MONO)


def heading(p, y, text):
    p.text(62, y, text, 10.1, BOLD)
    p.rule(y + 2, 62, 62 + p.c.stringWidth(text, BOLD, 10.1), INK, 0.65)


def grid(p, top, columns, rows, totals=()):
    """Print a fixed-pitch matrix with a stepped heading and ruled subtotals."""
    width = 80
    edge = 542 - len(columns) * width
    p.rule(top, edge, 542, INK)
    for i, label in enumerate(columns):
        p.text(edge + (i + 1) * width - 6, top + 13, label, 9, BOLD, right=True, width=width - 9)
        p.text(edge + (i + 1) * width - 6, top + 24, "EUR", 8, MONO, right=True)
    y = top + 30
    p.rule(y, color=INK)
    for row in rows:
        label, *values = row
        if label in totals:
            p.rule(y, color=INK)
            font = BOLD
        else:
            font = MONO
        p.text(66, y + 13, label, 9.3, font, width=edge - 70)
        for i, (_, value) in enumerate(zip(columns, values, strict=True)):
            if value is not None:
                p.text(
                    edge + (i + 1) * width - 6,
                    y + 13,
                    euros(value),
                    9.2,
                    font,
                    right=True,
                    width=width - 9,
                )
        y += 18
    p.rule(y, color=INK)
    p.rect(62, top + 30, 0.5, y - top - 30, INK)
    for i in range(len(columns) + 1):
        p.rect(edge + i * width, top, 0.5, y - top, INK)
    return y


def settlement(p, tax, refund):
    d = p.doc
    p.registration()
    p.text(62, 40, d.issuer, 10.5, BOLD)
    p.text(62, 61, "IdNr. Thomas   00 000 000 001", 9.6, MONO)
    p.text(62, 73, "IdNr. Julia    00 000 000 002", 9.6, MONO)
    p.text(62, 85, "Steuernummer   " + FILE_NUMBER, 9.6, BOLD)
    p.text(62, 97, "(bitte im Schriftverkehr anführen)", 8.6, MONO)
    p.text(364, 40, "00000 Hannover", 9.6, BOLD)
    p.text(542, 40, d.date, 9.6, BOLD, right=True)
    p.text(364, 53, "Musterwall 00", 9.6, MONO)
    p.text(364, 66, "Bezirk 04    Zimmer 2.14", 9.6, MONO)
    p.address()
    p.text(357, 155, "Bescheid für " + d.subject[-4:], 14, BOLD)
    p.text(421, 176, "über", 10, MONO)
    p.text(350, 193, "E i n k o m m e n s t e u e r", 10.4, BOLD)
    p.text(424, 208, "und", 10, MONO)
    p.text(371, 224, "Solidaritätszuschlag", 10.5, BOLD)
    p.text(62, 260, "F e s t s e t z u n g", 11, BOLD)
    heading(p, 283, "Art der Steuerfestsetzung")
    p.text(62, 301, d.subject, 9.8, BOLD)
    amended = d.key == "amended"
    note = (
        "Dieser Bescheid ersetzt den Erstbescheid für das Steuerjahr 2024."
        if amended
        else "Die Festsetzung erfolgt teilweise vorläufig. Einzelheiten siehe Blatt 4."
    )
    p.text(62, 315, note, 9.4, MONO)
    grid(
        p,
        337,
        ("Einkommenst.", "Solidar.-Z."),
        [
            ("Festgesetzt werden", tax, 0),
            ("ab Steuerabzug vom Arbeitslohn", tax + refund, 0),
            ("Verbleibender Betrag", -refund, 0),
        ],
        totals=("Verbleibender Betrag",),
    )
    heading(p, 456, "Abrechnung zum " + d.date)
    p.text(62, 480, "Erstattungsbetrag für das gesamte Steuerjahr", 10, MONO)
    p.text(542, 480, euros(refund) + " EUR", 11, BOLD, right=True)
    p.rule(487, color=INK)
    paragraph(
        p,
        511,
        "Bei der Abrechnung werden bereits geleistete Zahlungen angerechnet. Der hier ausgewiesene Jahresbetrag ist nicht mit einer einzelnen Kontobewegung gleichzusetzen."
        if amended
        else "Das Guthaben wird auf die für Ihre Erstattung angegebene Bankverbindung überwiesen, soweit es nicht mit offenen Beträgen verrechnet wird.",
    )
    paragraph(
        p,
        565,
        "Bitte prüfen Sie die gespeicherte Bankverbindung. Teilen Sie Änderungen unter Angabe der Steuernummer der zuständigen Finanzkasse mit. Über eine etwaige Verrechnung erhalten Sie eine gesonderte Mitteilung.",
    )
    heading(p, 643, "Weitere Hinweise")
    paragraph(
        p,
        665,
        "Die Berechnung und die Erläuterungen sind Bestandteil dieses Bescheids. Die Rechtsbehelfsbelehrung befindet sich auf dem letzten Blatt.",
    )
    p.rule(732, color=INK)
    p.text(62, 748, "Finanzkasse Musterbezirk", 9, BOLD)
    p.text(62, 761, "Postfach 00 04 71   00000 Hannover", 8.6, MONO)
    p.text(350, 748, "Sprechzeiten", 9, BOLD)
    p.text(350, 761, "Mo. und Do.   08.00 - 12.00 Uhr", 8.6, MONO)


def income_rows(year):
    pay = (46240, 32860) if year == "2023" else (47500, 33480)
    costs = [
        ("Fahrten zur Arbeitsstätte", 1260, 1080),
        ("Arbeitsmittel", 344, 256),
        ("Berufsverbände", 180, 156),
    ]
    insurance = [
        ("Altersvorsorge", 4280, 3080),
        ("Krankenversicherung", 3340, 2450),
        ("Pflegeversicherung", 712, 506),
    ]
    earnings = tuple(wage - sum(row[i] for row in costs) for i, wage in enumerate(pay, 1))
    premiums = tuple(sum(row[i] for row in insurance) for i in (1, 2))
    taxable = sum(earnings) - sum(premiums) - 360
    return [
        ("Bruttoarbeitslohn", *pay, sum(pay)),
        ("ab Werbungskosten", None, None, None),
        *(("  " + label, a, b, None) for label, a, b in costs),
        ("Einkünfte aus nichtselbständiger Arbeit", *earnings, sum(earnings)),
        ("Gesamtbetrag der Einkünfte", None, None, sum(earnings)),
        ("ab Vorsorgeaufwendungen", None, None, None),
        *(("  " + label, a, b, None) for label, a, b in insurance),
        ("Summe Vorsorgeaufwendungen", *premiums, sum(premiums)),
        ("ab Spenden und Mitgliedsbeiträge", None, None, 360),
        ("Zu versteuerndes Einkommen", None, None, taxable),
    ]


def bases(p, rows):
    heading(p, 159, "Ermittlung des zu versteuernden Einkommens")
    end = grid(
        p,
        180,
        ("Thomas", "Julia", "Insgesamt"),
        rows,
        totals=(
            "Einkünfte aus nichtselbständiger Arbeit",
            "Gesamtbetrag der Einkünfte",
            "Summe Vorsorgeaufwendungen",
            "Zu versteuerndes Einkommen",
        ),
    )
    heading(p, end + 39, "Angaben zu den Werbungskosten")
    paragraph(
        p,
        end + 61,
        "Für die Wege zwischen Wohnung und erster Tätigkeitsstätte wurden die erklärten Arbeitstage zugrunde gelegt. Tage ohne Fahrt zur Arbeitsstätte sind in den angesetzten Beträgen nicht enthalten.",
    )
    paragraph(
        p,
        end + 115,
        "Die Aufwendungen für Arbeitsmittel und die Beiträge zu Berufsverbänden sind den jeweiligen Personen zugeordnet. Erstattungen des Arbeitgebers wurden vor der Übernahme in die Berechnung abgezogen.",
    )
    paragraph(
        p,
        end + 169,
        "Die Abzüge für Vorsorgeaufwendungen ergeben sich aus den übermittelten Beitragsnachweisen. Gemeinsame Sonderausgaben sind ausschließlich in der rechten Spalte ausgewiesen.",
    )


def computation(p, tax, taxable):
    heading(p, 158, "Einkommensteuer")
    grid(
        p,
        178,
        ("Betrag",),
        [
            ("Zu versteuerndes Einkommen", taxable),
            ("Tarifliche Einkommensteuer nach dem Splittingtarif", tax + 228),
            ("ab Ermäßigung für haushaltsnahe Dienstleistungen", 228),
            ("Festzusetzende Einkommensteuer", tax),
        ],
        totals=("Festzusetzende Einkommensteuer",),
    )
    heading(p, 323, "Ermittlung der Steuerermäßigung")
    grid(
        p,
        343,
        ("Aufwand", "Ermäßigung"),
        [
            ("Anteilige Arbeitskosten laut Jahresabrechnung", 1140, 228),
            ("In der Berechnung berücksichtigt", None, 228),
        ],
        totals=("In der Berechnung berücksichtigt",),
    )
    heading(p, 455, "Solidaritätszuschlag")
    grid(
        p,
        475,
        ("Betrag",),
        [("Bemessungsgrundlage", tax), ("Festzusetzender Solidaritätszuschlag", 0)],
        totals=("Festzusetzender Solidaritätszuschlag",),
    )
    paragraph(
        p,
        592,
        "Für die Berechnung der Steuerermäßigung wurden ausschließlich die auf Ihren Haushalt entfallenden Arbeitskosten berücksichtigt. Die gesondert berechneten Materialkosten sind darin nicht enthalten.",
    )
    paragraph(
        p,
        651,
        "Bei der gemeinsamen Veranlagung ergibt sich ein Solidaritätszuschlag von 0,00 EUR. Die Anrechnung des Steuerabzugs vom Arbeitslohn entnehmen Sie der Abrechnung auf dem ersten Blatt.",
    )


def notes(p):
    amended = p.doc.key == "amended"
    y = 161
    for title, body in [
        (
            "Anrechnung der Lohnsteuer",
            "Die berichtigte elektronische Lohnsteuerbescheinigung wurde ausgewertet. Gegenüber der früheren Abrechnung hat sich die Höhe der anzurechnenden Lohnsteuer geändert. Die Einkünfte beider Personen und die tarifliche Steuer bleiben unverändert."
            if amended
            else "Die angerechnete Lohnsteuer beruht auf den elektronischen Bescheinigungen der Arbeitgeber. Bei mehreren Beschäftigungsverhältnissen sind die gemeldeten Beträge einer Person zusammengefasst. Einzelheiten können Sie den jeweiligen Jahresbescheinigungen entnehmen.",
        ),
        (
            "Zusammenveranlagung",
            "Die Einkünfte wurden für beide Personen zunächst getrennt ermittelt. Gemeinsame Aufwendungen, die erst nach der Zusammenrechnung abgezogen werden, erscheinen in der Gesamtspalte. Leere Felder in den Personenspalten bedeuten daher nicht, dass die Aufwendungen unberücksichtigt geblieben sind.",
        ),
        (
            "Versicherungsbeiträge",
            "Die bescheinigten Beiträge zur Kranken- und Pflegeversicherung wurden mit den vorliegenden Meldungen abgeglichen. In der Übersicht sind die für die Berechnung verwendeten Beträge nach Abzug der mitgeteilten Erstattungen dargestellt. Arbeitgeberanteile werden nicht noch einmal abgezogen.",
        ),
        (
            "Umfang der Vorläufigkeit",
            "Die vorläufige Festsetzung betrifft die Berechnung des Solidaritätszuschlags. Der Vorläufigkeitsvermerk bezieht sich ausschließlich auf diesen Punkt. Die übrigen in der Abrechnung ausgewiesenen Positionen bleiben davon unberührt.",
        ),
        (
            "Abgleich mit Ihren Unterlagen",
            "Vergleichen Sie die Beträge mit den Jahresbescheinigungen für den angegebenen Zeitraum. Bei einer Abweichung geben Sie bitte an, welche Zeile der Berechnung und welche Person betroffen sind. Für eine Zuordnung genügt eine Kopie des betreffenden Nachweises.",
        ),
        (
            "Belege",
            "Bewahren Sie die eingereichten Berechnungsunterlagen zusammen mit den zugehörigen Nachweisen auf. Falls wir weitere Angaben benötigen, erhalten Sie eine gesonderte Nachricht mit dem Aktenzeichen des Vorgangs.",
        ),
    ]:
        heading(p, y, title)
        y = paragraph(p, y + 20, body) + 20
    if y > 792:
        raise ValueError("Assessment notes exceed page length")


def remedies(p):
    y = 161
    for title, body in [
        (
            "Einspruch",
            "Gegen die Festsetzung können Sie innerhalb eines Monats nach Bekanntgabe Einspruch einlegen. Richten Sie den Einspruch an das auf dem ersten Blatt genannte Finanzamt. Sie können ihn schriftlich oder elektronisch übermitteln oder dort zur Niederschrift erklären.",
        ),
        (
            "Zuordnung des Einspruchs",
            "Geben Sie an, wer den Einspruch einlegt. Bezeichnen Sie bitte den angefochtenen Bescheid mit Datum, Steuernummer und Veranlagungsjahr. Teilen Sie mit, welche Feststellung Sie beanstanden und welche Änderung Sie beantragen.",
        ),
        (
            "Ergänzende Unterlagen",
            "Wenn Sie sich auf einzelne Beträge beziehen, nennen Sie bitte die dazugehörige Seite des Bescheids. Ordnen Sie die Belege den betreffenden Positionen zu und kennzeichnen Sie nachgereichte Unterlagen mit der Steuernummer.",
        ),
        (
            "Elektronische Übermittlung",
            "Für die Übermittlung über das Steuerportal wählen Sie im Bereich der Anträge das Formular für einen Einspruch. Die Übermittlungsbestätigung können Sie anschließend bei Ihren Unterlagen ablegen.",
        ),
        (
            "Datenschutzhinweis",
            "Das Finanzamt verarbeitet die Angaben zur Bearbeitung Ihrer Steuerangelegenheiten. Informationen zu den gespeicherten Daten und den zuständigen Ansprechpersonen erhalten Sie bei der im Briefkopf genannten Stelle. Bitte übermitteln Sie vertrauliche Angaben nur über die dafür vorgesehenen Zugänge.",
        ),
    ]:
        heading(p, y, title)
        y = paragraph(p, y + 21, body) + 25
    p.rule(691, color=INK)
    paragraph(
        p,
        715,
        "Dieser Bescheid wurde maschinell erstellt. Bei Rückfragen halten Sie bitte die Steuernummer und das Datum des Bescheids bereit.",
    )


def assessment(p: Page, refund: Decimal):
    d = p.doc
    year = d.subject[-4:]
    tax = Decimal(8480 if year == "2023" else 8373)
    if p.n == 1:
        settlement(p, tax, refund)
    else:
        p.text(62, 39, d.issuer, 10, BOLD)
        p.text(62, 53, "Steuernummer " + FILE_NUMBER + "    Thomas und Julia Bergmann", 9.5, MONO)
        p.text(542, 53, f"Seite {p.n}", 9.5, BOLD, right=True)
        p.text(62, 79, d.subject + " vom " + d.date, 9.6, BOLD)
        p.text(62, 121, " ".join(d.pages[p.n - 1]), 10.5, BOLD)
        rows = income_rows(year)
        if p.n == 2:
            bases(p, rows)
        elif p.n == 3:
            computation(p, tax, rows[-1][-1])
        elif p.n == 4:
            notes(p)
        else:
            remedies(p)
    p.text(62, 796, "Form. ESt 04   " + p.ref, 8, MONO)
    p.text(
        234,
        796,
        "- Fortsetzung auf Blatt " + str(p.n + 1) + " -"
        if p.n < len(d.pages)
        else "- Ende des Bescheids -",
        8,
        BOLD,
    )
    p.text(542, 796, "Veranlagung " + year, 8, MONO, right=True)
    p.folio()
