"""Source records for the Bergmann household. Dates are issue dates."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Document:
    issuer: str
    date: str
    subject: str
    pages: tuple[str, ...]
    scan: bool = False
    key: str = ""


CLUBS = ("TSV Linden e. V.", "Schwimmverein Hannover e. V.")
ADMISSIONS = (
    ("Thomas", 0, "01.01.2022", "L-3101"),
    ("Julia", 0, "01.01.2022", "L-3102"),
    ("Leon", 0, "01.09.2023", "L-3120"),
    ("Julia", 1, "01.03.2024", "S-8081"),
    ("Leon", 1, "01.03.2024", "S-8082"),
    ("Emma", 1, "01.06.2025", "S-8194"),
)


ASSESSMENT_SECTIONS = (
    "Besteuerungsgrundlagen",
    "Berechnung der Steuer",
    "Erläuterungen zur Festsetzung",
    "Rechtsbehelfsbelehrung",
)


def documents() -> dict[str, Document]:
    docs = {}

    def add(key, sender, date, title, *pages, scan=False):
        if key in docs or not pages:
            raise ValueError(key)
        docs[key] = Document(sender, date, title, pages, scan, key)

    tsv, swim = CLUBS
    for i, (name, club, date, number) in enumerate(ADMISSIONS, 1):
        add(
            f"join{i}",
            CLUBS[club],
            date,
            "Aufnahmebestätigung",
            f"Willkommen in unserem Verein!\nWir bestätigen die Aufnahme von {name} Bergmann zum {date}.\nMitgliedsnummer: {number}\nBitte geben Sie diese Nummer bei Rückfragen an. Der Mitgliedsausweis wird beim ersten Training ausgehändigt.\nMit sportlichen Grüßen\nIhre Mitgliederverwaltung",
            scan=i in {2, 5, 6},
        )
    add(
        "cancel",
        "Julia Bergmann",
        "15.09.2025",
        "Kündigung der Mitgliedschaft L-3102",
        "An den TSV Linden e. V.\nHiermit kündige ich meine Mitgliedschaft zum nächstmöglichen Termin. Bitte bestätigen Sie mir schriftlich, wann die Mitgliedschaft endet.\nJulia Bergmann",
        scan=True,
    )
    add(
        "exit",
        tsv,
        "22.09.2025",
        "Bestätigung zum Vorgang L-3102",
        "Sehr geehrte Frau Bergmann,\nwir bestätigen den Eingang Ihres Schreibens vom 15.09.2025.\nFür Julia Bergmann, L-3102, endet die Mitgliedschaft mit Ablauf des 31.12.2025. Ab Januar werden keine weiteren Beiträge eingezogen.\nIhre Geschäftsstelle",
    )
    add(
        "trial",
        "Klettergruppe Nordhang",
        "03.11.2026",
        "Einladung zum Probetraining",
        "Liebe Emma Bergmann,\nwir laden dich am 14.11.2026 zum kostenlosen Probetraining ein. Bitte bring Hallenschuhe mit. Über eine Aufnahme entscheidet der Vorstand nach Eingang eines gesonderten Antrags.",
    )
    for key, club, name, fee, scan in [
        ("thomas", tsv, "Thomas Bergmann (L-3101)", 144, False),
        ("leon", tsv, "Leon Bergmann (L-3120)", 72, True),
        ("julia", swim, "Julia Bergmann (S-8081)", 180, False),
        ("kids", swim, "Leon Bergmann (S-8082) und Emma Bergmann (S-8194)", 90, True),
    ]:
        add(
            key,
            club,
            "01.12.2026",
            "Beitragsübersicht 2026",
            f"Die folgenden Personen sind vom 01.01.2026 bis einschließlich 31.12.2026 aktive Mitglieder:\n{name}.\nDer Jahresbeitrag beträgt je Person {fee},00 EUR. Die Übersicht dient als Nachweis der Mitgliedschaft und enthält keine Zahlungsbestätigung.",
            scan=scan,
        )
    bank = "Wiesenbank · Kontoauszug"
    for idx, club in enumerate(CLUBS):
        add(
            f"mandate{idx}",
            club,
            "01.12.2025",
            "SEPA-Lastschriftmandat",
            f"Kontoinhaber: Thomas Bergmann\nMandatsreferenz: BG-77{idx}\nIch ermächtige den Verein, die fälligen Mitgliedsbeiträge per Lastschrift einzuziehen. Das Mandat gilt ab 01.01.2026 für die Beiträge der Familie Bergmann.\nThomas Bergmann",
            scan=bool(idx),
        )
        add(
            f"debit{idx}",
            bank,
            f"0{idx + 3}.02.2026",
            "Gebuchte Lastschrift",
            f"Familienkonto Bergmann\nEmpfänger: {club}\nVerwendungszweck: Jahresbeiträge 2026, BG-77{idx}\nBelastung: {216 if idx == 0 else 360},00 EUR\nStatus: endgültig gebucht",
        )
    add(
        "news",
        tsv,
        "01.04.2026",
        "Rundschreiben an Mitglieder des Vereins",
        *[
            f"Information für alle Mitglieder des TSV Linden e. V.\n{topic}\n{body}\nFragen zum Verein, zur Mitgliedschaft oder zum Beitrag beantwortet das Vereinsbüro mittwochs von 16 bis 18 Uhr. Bitte halten Sie Ihre Mitgliedsnummer bereit."
            for topic, body in [
                ("Sommerfest", "Am 20. Juni treffen wir uns auf dem Sportplatz."),
                ("Hallenzeiten", "Im Mai beginnt das Jugendtraining um 17 Uhr."),
                ("Mitgliederversammlung", "Anträge sind bis zum 18. Mai einzureichen."),
                ("Beiträge", "Die Mitgliedsbeiträge werden jährlich eingezogen."),
                ("Ferien", "In den Herbstferien pausiert der Übungsbetrieb."),
                ("Ehrenamt", "Für das Vereinsfest suchen wir Helferinnen und Helfer."),
            ]
        ],
    )
    adviser, office = "Steuerbüro Leinebogen", "Finanzamt Hannover-Musterbezirk"
    for year, estimate, assessment in [
        (2023, "3.050,00", "3.120,00"),
        (2024, "3.842,17", "3.627,45"),
    ]:
        add(
            f"forecast{year}",
            adviser,
            f"10.03.{year + 1}",
            f"Prognose Einkommensteuer {year}",
            f"Thomas und Julia Bergmann\nFür das Steuerjahr {year} erwarten wir eine Erstattung von {estimate} EUR. Diese Berechnung ist vorläufig. Der Bescheid bleibt abzuwarten.",
            scan=year == 2023,
        )
        add(
            f"tax{year}",
            office,
            f"12.05.{year + 1}",
            f"Erstbescheid zur Einkommensteuer {year}",
            f"Veranlagung Thomas und Julia Bergmann\nSteuerjahr: {year}\nFestgesetzte Erstattung: {assessment} EUR\nBitte prüfen Sie die gespeicherte Bankverbindung.",
            *ASSESSMENT_SECTIONS,
            scan=year == 2024,
        )
    add(
        "amended",
        office,
        "20.08.2025",
        "Geänderter Bescheid für 2024",
        "Thomas und Julia Bergmann\nDieser Bescheid ersetzt den Erstbescheid für das Steuerjahr 2024. Die Erstattung beträgt nun insgesamt 3.700,00 EUR. Bereits ausgezahlte Beträge werden angerechnet.",
        *ASSESSMENT_SECTIONS,
    )
    add(
        "forecast2025",
        adviser,
        "07.04.2026",
        "Prognose Einkommensteuer 2025",
        "Thomas und Julia Bergmann\nUnsere vorläufige Berechnung für 2025 ergibt eine voraussichtliche Erstattung von 2.980,00 EUR. Dies ist kein Bescheid.",
    )
    shop, insurer = "Werkstatt Am Kiesweg", "Fahrzeugschutz Musterland"
    add(
        "estimate",
        shop,
        "02.02.2026",
        "Kostenvoranschlag K-44",
        "Thomas Bergmann · Auftrag K-44\nInstandsetzung der hinteren Stoßstange und Lackierung. Geschätzter Gesamtpreis inklusive Umsatzsteuer: 1.950,00 EUR.",
        scan=True,
    )
    add(
        "invoice",
        shop,
        "12.02.2026",
        "Rechnung W-2602",
        "Thomas Bergmann · Auftrag K-44\nReparatur der hinteren Stoßstange\nErsatzteile brutto: 842,37 EUR\nArbeitslohn und Lackierung brutto: 1.000,00 EUR\nDie Zusammenfassung finden Sie auf der Folgeseite.",
        "Auftrag K-44 · Rechnung W-2602\nRechnungsbetrag brutto: 1.842,37 EUR\nZahlbar bis zum 26.02.2026. Bitte die Rechnungsnummer angeben.",
    )
    add(
        "reminder",
        shop,
        "02.03.2026",
        "Zahlungserinnerung",
        "Thomas Bergmann\nFür die Rechnung W-2602 ist noch kein Zahlungseingang verbucht. Falls Sie bereits gezahlt haben, betrachten Sie dieses Schreiben als gegenstandslos.",
        scan=True,
    )
    add(
        "paid",
        bank,
        "05.03.2026",
        "Überweisung",
        "Thomas Bergmann\nEmpfänger: Werkstatt Am Kiesweg\nVerwendungszweck: W-2602\nGebuchte Belastung: 1.842,37 EUR",
        scan=True,
    )
    add(
        "coverage",
        insurer,
        "08.03.2026",
        "Schadennummer F-900",
        "Versicherungsnehmer Thomas Bergmann\nFür die Werkstattrechnung W-2602 übernehmen wir maximal 1.500,00 EUR. Die Auszahlung wird getrennt veranlasst.",
    )
    add(
        "refund",
        bank,
        "12.03.2026",
        "Gutschrift",
        "Thomas Bergmann\nAuftraggeber: Fahrzeugschutz Musterland\nVerwendungszweck: Erstattung F-900\nGebuchte Gutschrift: 1.500,00 EUR",
    )
    add(
        "old",
        shop,
        "12.02.2025",
        "Rechnung W-2502",
        "Thomas Bergmann\nInspektion mit Ölwechsel. Rechnungsbetrag brutto: 312,80 EUR. Zahlung bei Abholung erbeten.",
        scan=True,
    )
    add(
        "pickup",
        shop,
        "13.02.2026",
        "Abholschein K-44",
        "Fahrzeug nach Reparatur abgeholt von Thomas Bergmann. Kilometerstand bei Abholung: 48.720 km. Der Zweitschlüssel wurde zurückgegeben.",
    )
    utility = "Stromversorgung Leinefeld"
    for year, kwh, cost, advance in [
        (2024, "3.200", "1.080,00", "1.020,00"),
        (2025, "2.900", "1.044,00", "1.080,00"),
    ]:
        add(
            f"power{year}",
            utility,
            f"20.01.{year + 1}",
            f"Stromabrechnung {year}",
            f"Julia Bergmann · Vertrag E-81\nZeitraum: 01.01.{year} bis 31.12.{year}\nVerbrauch: {kwh} kWh\nGesamtkosten: {cost} EUR\nAngerechnete Abschläge: {advance} EUR",
            scan=year == 2025,
        )
    add(
        "contract",
        utility,
        "15.12.2023",
        "Stromvertrag E-81",
        "Julia Bergmann\nLieferbeginn: 01.01.2024\nArbeitspreis: 30,00 Cent je kWh\nGrundpreis: 120,00 EUR im Jahr\nZählernummer: Z-151",
    )
    add(
        "tariff",
        utility,
        "15.11.2024",
        "Nachtrag zum Vertrag E-81",
        "Julia Bergmann\nAb dem 01.01.2025 gilt ein Arbeitspreis von 32,00 Cent je kWh. Der jährliche Grundpreis sinkt auf 116,00 EUR.",
        scan=True,
    )
    add(
        "powercredit",
        bank,
        "03.02.2026",
        "Gutschrift zum Stromvertrag",
        "Julia Bergmann\nStromversorgung Leinefeld · E-81\nGuthaben Stromabrechnung 2025\nGebuchte Gutschrift: 36,00 EUR",
    )
    add(
        "meterA",
        utility,
        "02.01.2026",
        "Ableseprotokoll A",
        "Zähler Z-151 · 31.12.2025, 23:59 Uhr\nAbgelesener Stand: 18.400 kWh\nZustand der Plombe: intakt",
        scan=True,
    )
    add(
        "meterB",
        utility,
        "02.01.2026",
        "Ableseprotokoll B",
        "Zähler Z-151 · 31.12.2025, 23:59 Uhr\nAbgelesener Stand: 18.460 kWh\nZustand der Plombe: beschädigt",
    )
    add(
        "advance",
        utility,
        "01.02.2026",
        "Abschlagsplan E-81",
        "Julia Bergmann\nVon März bis einschließlich Dezember 2026 ist jeweils am Monatsersten ein Abschlag von 95,00 EUR fällig. Bitte keine Barzahlungen leisten.",
    )
    return docs
