"""Synthetic rent account and household insurance records. Monetary inputs are cents."""

from .archive import Document

MANAGER = "Hofbogen Wohnbau GmbH"
INSURER = "Nordfalter Versicherung AG"
TENANTS = "Julia und Thomas Bergmann"
PLUMBER = "Rohrwerk Lindental"
BANK = "Wiesenbank · Kontoauszug"
LEASE = "MV 017-06"
POLICY = "HR 81 046 287"
CLAIM = "LW 26-7413"

# Amounts allocated to the flat. The building has eight equal-sized units.
CHARGES = (
    ("Grundsteuer", "Fläche", 24280, 25440, 25940),
    ("Wasser und Abwasser", "Fläche", 31520, 33500, 35700),
    ("Abfallentsorgung", "Einheiten", 15840, 16300, 18250),
    ("Treppenhausreinigung", "Einheiten", 13500, 14720, 15280),
    ("Gartenpflege", "Fläche", 14728, 16212, 17280),
    ("Hauswart", "Fläche", 20760, 22204, 23152),
    ("Allgemeinstrom", "Einheiten", 3540, 4100, 4270),
    ("Gebäudeversicherung", "Fläche", 18320, 19100, 21120),
    ("Winterdienst", "Fläche", 4975, 5070, 5690),
)
HEATING = {2023: 137997, 2024: 159137, 2025: 158250}
ADVANCES = 12 * (14500 + 10000)
REPAIR = 16644
LOSS = (
    ("Wollteppich", "09/2023", 24900),
    ("Bücherregal", "02/2024", 39400),
    ("Malerarbeiten Wand", "Angebot", 30000),
)
DEDUCTIBLE = 15000
PAYOUT = sum(item[2] for item in LOSS[:2]) - DEDUCTIBLE


def euro(cents):
    whole, fraction = divmod(abs(cents), 100)
    return f"{whole:,}".replace(",", ".") + f",{fraction:02d} EUR"


def charges(year, original=False):
    return [
        (label, key, values[year - 2023] + (REPAIR if original and label == "Hauswart" else 0))
        for label, key, *values in CHARGES
    ]


def balance(year, original=False):
    return sum(value for _, _, value in charges(year, original)) + HEATING[year] - ADVANCES


def household_documents():
    records = {}

    def add(key, issuer, date, subject, *pages, scan=False):
        records[key] = Document(issuer, date, subject, pages, scan, key)

    def transfer(key, date, title, party, reference, amount, scan=False):
        direction = "Belastung" if amount < 0 else "Gutschrift"
        add(
            key,
            BANK,
            date,
            title,
            f"Julia Bergmann\n{party}\n{reference}\n{direction}: {euro(amount)}",
            scan=scan,
        )

    add(
        "lease",
        MANAGER,
        "18.07.2022",
        "Mietvertrag für Wohnraum",
        "Mieträume, Mietbeginn und monatliche Zahlungen",
        "Sicherheit, Übergabe und Vereinbarungen",
        scan=True,
    )
    add(
        "rent",
        MANAGER,
        "12.09.2024",
        "Vereinbarung zur Änderung der Grundmiete",
        "Wir haben uns darauf verständigt, die monatliche Nettokaltmiete ab dem 01.01.2025 anzupassen. Die bisherige Vereinbarung zur Höhe der Betriebskostenvorauszahlungen bleibt bestehen.\nBitte ändern Sie Ihren Dauerauftrag zum Jahreswechsel. Die übrigen Vereinbarungen aus dem Mietvertrag gelten unverändert.",
        scan=True,
    )
    for key, year, date, title, scan in [
        ("cost23", 2023, "19.06.2024", "Betriebskostenabrechnung 2023", False),
        ("cost24", 2024, "11.06.2025", "Betriebskostenabrechnung 2024", True),
        ("revised24", 2024, "18.07.2025", "Berichtigte Betriebskostenabrechnung 2024", False),
        ("cost25", 2025, "12.05.2026", "Betriebskostenabrechnung 2025", True),
    ]:
        add(
            key,
            MANAGER,
            date,
            title,
            "Abrechnungsergebnis und Vorauszahlungen",
            "Einzelaufstellung und Verteilerschlüssel",
            scan=scan,
        )
    transfer(
        "rentPaid",
        "26.06.2025",
        "Überweisung Betriebskosten",
        MANAGER,
        f"{LEASE} BK 2024 Abrechnung vom 11.06.2025",
        -balance(2024, True),
    )
    add(
        "rentLetter",
        TENANTS,
        "30.06.2025",
        "Einwand zur Abrechnung für 2024",
        "in der Abrechnung vom 11. Juni ist uns der hohe Betrag für den Hauswart aufgefallen. Bei der Belegeinsicht am Freitag haben wir in der Aufstellung auch die Reparatur der Hauseingangstür gefunden.\nBitte prüfen Sie, ob diese Rechnung versehentlich bei den laufenden Kosten gelandet ist. Auf die Reparatur entfallen laut Beleg 1.331,52 EUR für das ganze Haus.\nDie Nachzahlung haben wir bereits am 26.06.2025 überwiesen. Falls sich ein Guthaben ergibt, überweisen Sie es bitte auf das Konto zurück, von dem wir die Miete zahlen.",
        scan=True,
    )
    transfer(
        "rentRefund",
        "24.07.2025",
        "Gutschrift Betriebskosten",
        MANAGER,
        f"{LEASE} Erstattung BK 2024 Korrektur",
        REPAIR,
        scan=True,
    )
    add(
        "advanceRent",
        MANAGER,
        "15.05.2026",
        "Neue monatliche Vorauszahlungen",
        "auf Grundlage der letzten Jahresabrechnung haben wir Ihre Vorauszahlungen neu berechnet. Die unten aufgeführten Beträge gelten erstmals für die Miete im Juli 2026.\nBitte stellen Sie Ihren Dauerauftrag ab 01.07.2026 auf die neue Gesamtmiete um. Der Saldo aus der Jahresabrechnung 2025 wird getrennt verbucht.",
    )

    add(
        "policy",
        INSURER,
        "16.12.2022",
        "Versicherungsschein Hausrat",
        "Vertragsdaten und versicherte Gefahren",
        "Leistungsübersicht und besondere Vereinbarungen",
        scan=True,
    )
    for year, previous, current in [(2025, 12600, 13200), (2026, 13200, 14520)]:
        add(
            f"premium{year}",
            INSURER,
            f"14.11.{year - 1}",
            f"Beitragsrechnung Hausrat {year}",
            f"Für die kommende Versicherungsperiode ändert sich Ihr Beitrag von {euro(previous)} auf {euro(current)}. Die vereinbarte Selbstbeteiligung bleibt unverändert.\nWir buchen den Jahresbeitrag zum 02.01.{year} vom hinterlegten Konto ab. Bitte informieren Sie uns vorab, wenn sich Ihre Bankverbindung geändert hat.",
            scan=year == 2025,
        )
    add(
        "water",
        INSURER,
        "09.11.2026",
        "Schadenanzeige Leitungswasser",
        "Als ich nach Hause kam, stand Wasser in der Küche und im Flur. Ich habe das Eckventil geschlossen und mit unserem Nachbarn das Wasser aufgenommen. Der Teppich war völlig durchnässt. Das unterste Brett vom Regal im Flur ist aufgequollen.",
        "Verzeichnis der beschädigten Sachen",
        scan=True,
    )
    add(
        "denial",
        INSURER,
        "16.11.2026",
        "Entscheidung zu Ihrem Wasserschaden",
        "wir haben Ihre Schadenanzeige und die Fotos geprüft. Aus den Unterlagen geht nicht hervor, woher das Wasser kam. Insbesondere lässt sich ein Austritt aus einer angeschlossenen Leitung bisher nicht feststellen.\nWir lehnen eine Entschädigung nach aktuellem Stand ab. Eine Zahlung wird nicht veranlasst.\nFalls der Fachbetrieb die Ursache inzwischen feststellen konnte, senden Sie uns bitte den Arbeitsbericht mit Angabe der Schaden-Nr. zu. Wir prüfen den Vorgang dann erneut.",
    )
    add(
        "service",
        PLUMBER,
        "18.11.2026",
        "Arbeitsbericht Kundendienst",
        "Druckprobe am Zulauf der Spülmaschine durchgeführt. Wasser tritt an der aufgeplatzten Presshülse des Zulaufschlauchs unter der Spüle aus. Eckventil und Abflussleitung trocken.\nZulaufschlauch ausgetauscht, Gerät angeschlossen und Probelauf durchgeführt. Anschluss unter Betriebsdruck dicht.",
        scan=True,
    )
    add(
        "appeal",
        "Julia Bergmann",
        "19.11.2026",
        "Widerspruch gegen die Ablehnung",
        "mit Ihrem Schreiben vom 16.11.2026 haben Sie die Regulierung abgelehnt, weil die Ursache für den Wasserschaden nicht feststand. Bitte prüfen Sie Ihre Entscheidung noch einmal.\nDer Installateur war gestern bei uns. Der Zulaufschlauch der Spülmaschine war defekt. Im Anhang finden Sie den Arbeitsbericht sowie die Aufstellung der beschädigten Gegenstände.\nIch bitte um eine schriftliche Rückmeldung, welche Kosten Sie übernehmen.",
        scan=True,
    )
    add(
        "settlement",
        INSURER,
        "04.12.26",
        "Abrechnung Ihres Hausratschadens",
        "nach Eingang des Arbeitsberichts haben wir den Schaden erneut geprüft. Der Bericht bestätigt den Austritt von Leitungswasser am Zulaufschlauch der Spülmaschine. Unsere Ablehnung vom 16.11.2026 nehmen wir zurück.\nWir berücksichtigen den Teppich und das Regal. Für den Anstrich der Gebäudewand leisten wir aus dem Hausratvertrag keine Entschädigung. Bitte wenden Sie sich dazu an Ihre Hausverwaltung.\nDie Auszahlung weisen wir auf Ihr hinterlegtes Konto an. Die Berechnung finden Sie auf dem zweiten Blatt.",
        "Ermittlung der Entschädigung",
        scan=True,
    )
    transfer(
        "insurancePaid",
        "08.12.2026",
        "Gutschrift Hausratversicherung",
        INSURER,
        f"{CLAIM} Entschädigung Leitungswasser",
        PAYOUT,
    )
    return records
