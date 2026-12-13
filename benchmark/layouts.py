"""Document-specific layouts for the synthetic household archive."""

import re
from decimal import Decimal

from .stationery import BOLD, GREY, HOME, INK, MONO, REG, Page


def money(value):
    return f"{value:,.2f}".translate(str.maketrans(",.", ".,")) + " EUR"


def amount(text):
    number = re.search(r"([\d.]+,\d\d) EUR", text)[1]
    return Decimal(number.replace(".", "").replace(",", "."))


def booking(p: Page, body):
    d = p.doc
    holder, party, reference, entry, *_ = body.splitlines()
    debit = "Belastung" in entry
    p.registration()
    p.mark(88, 56)
    p.text(125, 62, "Wiesenbank", 25, BOLD, p.color)
    p.text(542, 50, "Online-Banking", 10, BOLD, right=True)
    p.text(542, 65, "Kontoumsätze   /   Einzelbeleg", 9, right=True)
    p.rule(83, color=p.color, weight=2)
    p.text(62, 115, d.issuer, 12, BOLD)
    p.text(542, 115, "Auszug vom " + d.date, 10, right=True)
    p.text(62, 151, holder, 11)
    p.text(62, 168, "Girokonto Privat   ·   DE00 0000 0000 0000 0000 00", 10, MONO)
    p.text(62, 225, d.subject, 17, BOLD)
    p.table(
        247,
        [86, 83, 194, 117],
        [
            ("Buchung", "Wertstellung", "Buchungsart", "Betrag"),
            (
                d.date,
                d.date,
                ("SEPA-Lastschrift" if d.key.startswith("debit") else "SEPA-Überweisung"),
                ("- " if debit else "+ ") + money(amount(entry)),
            ),
        ],
        right=(3,),
        height=31,
    )
    for i, (label, value) in enumerate(
        [
            ("Zahlungsempfänger" if debit else "Auftraggeber", party.split(": ")[-1]),
            ("Verwendungszweck", reference.split(": ")[-1]),
            ("Buchungstext", "Belastung" if debit else "Gutschrift"),
            ("Status", "Endgültig gebucht"),
            ("Ende-zu-Ende-Referenz", "E2E-" + d.date[::-1].replace(".", "") + "-" + p.ref),
            ("Bankreferenz", "WB / " + p.ref + " / 004"),
        ]
    ):
        y = 350 + i * 34
        p.text(62, y, label, 9, REG, GREY)
        p.text(223, y, value, 10, MONO, width=315)
        p.rule(y + 11)
    p.text(62, 609, "Hinweis zu diesem Umsatz", 10, BOLD)
    p.para(
        630,
        "Dieser Beleg enthält ausschließlich die ausgewählte Kontobewegung. Weitere Buchungen des Tages und die Entwicklung Ihres Kontostands finden Sie im monatlichen Kontoauszug in Ihrem elektronischen Postfach. Bitte prüfen Sie die Angaben und teilen Sie uns Unstimmigkeiten zeitnah mit.",
        size=9.1,
    )
    p.barcode(62, 698)
    p.text(542, 714, "Rechenzentrum Hannover    /    Beleg " + p.ref, 7.8, MONO, right=True)
    p.footer()


def assessment(p: Page, body):
    d = p.doc
    year = d.subject[-4:]
    refund = amount(body)
    p.registration()
    p.text(62, 49, d.issuer, 12, "Courier-Bold")
    p.text(542, 49, "Hannover, " + d.date, 10, MONO, right=True)
    p.text(62, 66, "Steuernummer  00/000/00001", 10, MONO)
    p.text(62, 81, "Veranlagung   Bezirk 04", 10, MONO)
    p.text(542, 66, "Zimmer  2.14", 9, MONO, right=True)
    p.text(542, 81, "Postfach 00 04 71", 9, MONO, right=True)
    p.address()
    p.text(375, 148, "B E S C H E I D", 15, "Courier-Bold")
    p.text(375, 168, "für " + year + " über", 10, MONO)
    p.text(375, 183, "Einkommensteuer und", 10, MONO)
    p.text(375, 198, "Solidaritätszuschlag", 10, MONO)
    p.barcode(62, 229)
    p.text(62, 276, d.subject, 13, "Courier-Bold")
    p.text(62, 302, "Festsetzung", 11, "Courier-Bold")
    tax = Decimal(12000) - refund
    p.table(
        312,
        [191, 112, 92, 85],
        [
            ("Beträge in EUR", "Einkommensteuer", "SolZ", "Gesamt"),
            ("Festgesetzt werden", money(tax)[:-4], "0,00", money(tax)[:-4]),
            ("Steuerabzug vom Lohn", "12.000,00", "0,00", "12.000,00"),
            ("Verbleibender Betrag", "-" + money(refund)[:-4], "0,00", "-" + money(refund)[:-4]),
        ],
        right=(1, 2, 3),
        mono=True,
        summary=True,
    )
    p.text(62, 438, "Abrechnung", 11, "Courier-Bold")
    p.text(62, 461, "Festgesetzte Erstattung insgesamt", 10, MONO)
    p.text(542, 461, money(refund), 11, "Courier-Bold", right=True)
    p.rule(470)
    note = (
        "Dieser Bescheid ersetzt den Erstbescheid für das Steuerjahr 2024. Bereits ausgezahlte Beträge werden angerechnet."
        if d.key == "amended"
        else "Bitte prüfen Sie die gespeicherte Bankverbindung. Änderungen sind der zuständigen Stelle schriftlich mitzuteilen."
    )
    p.para(491, note, size=9.4, font=MONO)
    p.text(62, 561, "Erläuterungen zur Festsetzung", 11, "Courier-Bold")
    p.para(
        583,
        "Bei der Zusammenveranlagung wurden die elektronisch übermittelten Lohnsteuerbescheinigungen beider Personen berücksichtigt. Die angesetzten Vorsorgeaufwendungen beruhen auf den Meldungen der Versicherungsträger.",
        size=9.4,
        font=MONO,
    )
    p.para(
        649,
        "Bei Rückfragen zur Berechnung geben Sie bitte das Veranlagungsjahr, die oben genannte Steuernummer und das Datum dieses Schreibens an. Bewahren Sie den Bescheid bei Ihren Steuerunterlagen auf.",
        size=9.4,
        font=MONO,
    )
    p.rule(746)
    p.text(62, 763, "Öffnungszeiten: Montag und Donnerstag von 08:00 bis 12:00 Uhr", 8.6, MONO)
    p.text(62, 779, "Maschinell erstellt    /    Druckkennung " + p.ref, 8.6, MONO)
    p.folio()


def electricity(p: Page, body):
    year = p.doc.subject[-4:]
    _, period, quantity, cost, paid = body.splitlines()
    period = period.split(": ")[1]
    units = quantity.split(": ")[1]
    total, advance = amount(cost), amount(paid)
    base = Decimal(116 if year == "2025" else 120)
    rate = "32,00" if year == "2025" else "30,00"
    p.text(62, 289, "Ihre Verbrauchsstelle", 10, BOLD)
    p.text(542, 289, "Vertrag E-81   /   Strom direkt", 9, BOLD, right=True)
    p.text(62, 305, ", ".join(HOME) + "   ·   Zähler Z-151", 9.6)
    p.table(
        327,
        [137, 163, 87, 93],
        [
            ("Position", "Abrechnungszeitraum", "Menge", "Bruttobetrag"),
            ("Verbrauch", period, units, money(total - base)),
            ("Grundpreis", period, "1 Jahr", money(base)),
            ("Gesamtkosten", "", "", money(total)),
        ],
        right=(2, 3),
        summary=True,
    )
    p.para(
        443,
        f"Arbeitspreis einschließlich Umsatzsteuer: {rate} ct/kWh. Die Verbrauchsmenge ergibt sich aus der Ablesung für den angegebenen Lieferzeitraum.",
        size=8.7,
    )
    p.table(
        491,
        [264, 100, 116],
        [
            ("Abrechnung Ihres Vertragskontos", "Zeitraum", "Betrag"),
            ("Gesamtkosten", year, money(total)),
            ("Angerechnete Abschläge", year, money(advance)),
            (
                "Ihr Guthaben" if total < advance else "Ihre Nachzahlung",
                "",
                money(abs(total - advance)),
            ),
        ],
        right=(1, 2),
        summary=True,
    )
    p.para(
        616,
        "Bitte vergleichen Sie die abgerechneten Abschläge mit den Zahlungen auf Ihrem Konto. Einzelheiten zur künftigen Höhe Ihrer Abschläge erhalten Sie in einem gesonderten Schreiben.",
        size=9.7,
    )
    p.text(62, 679, "Fragen zur Jahresabrechnung?", 10, BOLD, p.color)
    p.para(
        697,
        "Halten Sie bei Rückfragen Ihre Vertragsnummer und die Nummer des Stromzählers bereit. Beide Angaben finden Sie im oberen Teil der Rechnung. Im Kundenportal können Sie Ihre Verbrauchsdaten als Datei abrufen.",
        size=8.6,
    )


def garage(p: Page, body):
    key = p.doc.key
    old = key == "old"
    p.table(
        284,
        [120, 139, 112, 109],
        [
            ("Kunden-Nr.", "Fahrzeug", "Kennzeichen", "Auftrag"),
            ("400 721", "Kombi / Benzin", "H - XX 000", "I-25" if old else "K-44"),
        ],
    )
    if key == "pickup":
        p.text(62, 372, "Übergabeprotokoll", 12, BOLD)
        p.para(398, body)
        p.table(
            460,
            [260, 110, 110],
            [
                ("Prüfpunkt", "erledigt", "offen"),
                ("Sichtprüfung Karosserie", "X", ""),
                ("Schlüssel übergeben", "X", ""),
                ("Fahrzeugpapiere vollständig", "X", ""),
            ],
            right=(1, 2),
        )
        p.signature(80, 645, "T. Bergmann")
        p.rule(651, 62, 270)
        p.rule(651, 320, 542)
        p.text(62, 667, "Unterschrift Abholer", 8)
        p.text(320, 667, "Unterschrift Serviceannahme", 8)
        return
    if key == "reminder":
        p.text(62, 381, "Sehr geehrter Herr Bergmann,", 11)
        p.para(416, body.splitlines()[1])
        p.para(
            486,
            "Bitte verwenden Sie als Verwendungszweck die vollständige Rechnungsnummer, damit wir Ihre Zahlung richtig zuordnen können. Für eine Kopie der Rechnung wenden Sie sich bitte an die Serviceannahme.",
        )
        p.text(62, 590, "Mit freundlichen Grüßen", 10)
        p.signature(64, 629, "R. Heuer")
        p.text(62, 651, "R. Heuer   /   Buchhaltung", 9)
        return
    if p.n == 2:
        p.para(
            362,
            "Reparatur der hinteren Stoßstange gemäß Arbeitsauftrag. Die einzelnen Positionen sind auf Blatt 1 ausgewiesen.",
        )
        p.table(
            414,
            [190, 88, 102, 100],
            [
                ("Zusammenfassung", "USt.-Satz", "Netto", "USt."),
                ("Teile und Leistungen", "19 %", "1.548,21 EUR", "294,16 EUR"),
            ],
            right=(1, 2, 3),
        )
        p.text(62, 500, "Rechnungsbetrag brutto", 13, BOLD)
        p.text(542, 500, money(amount(body)), 14, BOLD, right=True)
        p.rule(512, color=INK, weight=1.6)
        p.para(551, body.splitlines()[-1])
        p.para(
            610,
            "Bitte bewahren Sie diesen Beleg mit den Fahrzeugunterlagen auf. Bei Rückfragen zu den durchgeführten Arbeiten geben Sie bitte die Auftragsnummer und das amtliche Kennzeichen an.",
            size=9,
        )
        return
    if old:
        rows = [
            ("01", "Ölfiltereinsatz", "1 St.", "22,80", "22,80"),
            ("02", "Motoröl 5W-30", "5 l", "18,00", "90,00"),
            ("03", "Inspektion mit Ölwechsel", "2 Std.", "100,00", "200,00"),
        ]
    elif key == "estimate":
        rows = [
            ("01", "Stoßfänger hinten, grundiert", "1 St.", "815,00", "815,00"),
            ("02", "Kleinmaterial", "1 Satz", "55,00", "55,00"),
            ("03", "Aus- und Einbau", "4 Std.", "120,00", "480,00"),
            ("04", "Lackierung inkl. Material", "1 St.", "600,00", "600,00"),
        ]
    else:
        rows = [
            ("01", "Stoßfänger hinten, grundiert", "1 St.", "799,37", "799,37"),
            ("02", "Haltesatz links / rechts", "2 St.", "21,50", "43,00"),
            ("", "Ersatzteile brutto", "", "", "842,37 EUR"),
            ("03", "Montage und Anpassung", "4 Std.", "120,00", "480,00"),
            ("04", "Lackierung inkl. Material", "1 St.", "520,00", "520,00"),
            ("", "Arbeitslohn und Lackierung brutto", "", "", "1.000,00 EUR"),
        ]
    p.text(
        62,
        365,
        "Inspektion mit Ölwechsel" if old else "Instandsetzung der hinteren Stoßstange",
        11,
        BOLD,
    )
    end = p.table(
        381,
        [38, 210, 58, 77, 97],
        [("Pos.", "Bezeichnung", "Menge", "Einzel EUR", "Brutto EUR"), *rows],
        right=(2, 3, 4),
        summary=True,
        height=24,
    )
    if key == "invoice":
        p.text(542, end + 32, "Fortsetzung und Rechnungsbetrag auf Seite 2", 10, BOLD, right=True)
    else:
        p.text(
            62,
            end + 35,
            "Rechnungsbetrag brutto" if old else "Voraussichtlicher Gesamtpreis",
            12,
            BOLD,
        )
        p.text(542, end + 35, money(amount(body)), 13, BOLD, right=True)
        p.rule(end + 46, color=INK)
        p.para(
            end + 77,
            "Zahlung bei Abholung erbeten. Die aufgeführten Beträge enthalten die Umsatzsteuer."
            if old
            else "Alle Preise verstehen sich inklusive Umsatzsteuer. Die Kalkulation erfolgt nach äußerer Besichtigung. Verdeckte Schäden können erst nach der Demontage beurteilt werden.",
        )
    p.para(
        691,
        "Ausgebaute Teile werden der Wiederverwertung zugeführt. Bitte sprechen Sie uns vor Arbeitsbeginn an, wenn Sie die Altteile mitnehmen möchten. Lackierarbeiten erfolgen nach dem am Fahrzeug ermittelten Farbton.",
        size=8.7,
    )


def club(p: Page, body):
    d = p.doc
    if d.key.startswith("join"):
        lines = body.splitlines()
        p.text(62, 301, lines[0], 12, BOLD)
        p.para(330, lines[1])
        p.table(
            364,
            [182, 130, 168],
            [
                ("Mitglied", "Eintritt", "Mitgliedsnummer"),
                (
                    lines[1].split("Aufnahme von ")[1].split(" zum")[0],
                    d.date,
                    lines[2].split(": ")[1],
                ),
            ],
            height=27,
        )
        p.para(
            455,
            lines[3]
            + " Halten Sie dazu dieses Schreiben bereit. Die Trainingszeiten stimmen Sie bitte direkt mit der jeweiligen Abteilung ab.",
        )
        p.para(
            518,
            "Sollte sich Ihre Anschrift oder Bankverbindung ändern, teilen Sie uns die neuen Daten bitte rechtzeitig schriftlich mit. Ihre Mitgliedsdaten werden zentral in der Geschäftsstelle verwaltet.",
        )
        p.text(62, 612, "Mit sportlichen Grüßen", 10)
        p.signature(64, 652, "S. Hagedorn" if p.office.domain == "tsv-linden" else "M. Lüders")
        p.text(62, 674, "Ihre Mitgliederverwaltung", 9, BOLD)
        p.text(
            62,
            720,
            "Anlagen: Vereinssatzung, Beitragsordnung und Hinweise zum Datenschutz",
            8,
            REG,
            GREY,
        )
    elif d.key.startswith("mandate"):
        p.text(62, 296, "Wiederkehrende Zahlungen   /   SEPA-Basislastschrift", 10, BOLD)
        for i, (name, value) in enumerate(
            [
                ("Zahlungsempfänger", d.issuer),
                ("Mandatsreferenz", body.splitlines()[1].split(": ")[1]),
                ("Kontoinhaber", "Thomas Bergmann"),
                ("Anschrift", ", ".join(HOME)),
                ("IBAN", "DE00 0000 0000 0000 0000 00"),
                ("Kreditinstitut", "Wiesenbank"),
            ]
        ):
            y = 320 + i * 35
            p.rect(62, y, 136, 35, "#ecedee")
            p.text(70, y + 22, name, 9, REG, GREY)
            p.text(213, y + 22, value, 11, MONO)
            p.rule(y + 35)
        p.para(561, body.splitlines()[2], size=10)
        p.para(
            615,
            "Zugleich weise ich das oben genannte Kreditinstitut an, die von diesem Verein auf mein Konto gezogenen Lastschriften einzulösen. Für Änderungen an diesem Mandat ist die Mandatsreferenz anzugeben.",
            size=8.7,
        )
        p.text(72, 699, "Hannover, " + d.date, 10)
        p.signature(340, 697, "Thomas Bergmann")
        p.rule(707, 62, 273)
        p.rule(707, 318, 542)
        p.text(62, 720, "Ort, Datum", 8.5)
        p.text(318, 720, "Unterschrift des Kontoinhabers", 8.5)
    elif d.subject.startswith("Beitragsübersicht"):
        p.para(303, "Guten Tag,")
        p.para(
            332,
            "hiermit bestätigen wir die aktive Mitgliedschaft der nachstehend aufgeführten Personen für den Zeitraum vom 01.01.2026 bis einschließlich 31.12.2026.",
        )
        members = re.findall(r"(\w+ Bergmann) \(([^)]+)\)", body)
        fee = amount(body)
        p.table(
            401,
            [153, 105, 113, 109],
            [
                ("Name", "Mitglieds-Nr.", "Status", "Jahresbeitrag"),
                *((name, num, "aktiv", money(fee)) for name, num in members),
                ("Beitrag gesamt", "", "", money(fee * len(members))),
            ],
            right=(3,),
            summary=True,
            height=26,
        )
        p.para(
            552,
            "Die ausgewiesenen Beträge beziehen sich auf das volle Kalenderjahr. Diese Übersicht dient als Nachweis der Mitgliedschaft und enthält keine Zahlungsbestätigung.",
        )
        p.para(621, "Mit sportlichen Grüßen")
        p.text(62, 645, "Ihre Mitgliederverwaltung", 10, BOLD)
        p.para(
            704,
            "Dieses Schreiben wurde aus dem Mitgliederverzeichnis erstellt und ist ohne Unterschrift gültig.",
            size=8.5,
        )
    elif d.key == "news":
        _, title, info, contact = body.splitlines()
        p.rect(62, 294, 480, 88, p.color)
        p.text(80, 320, f"VEREINSNACHRICHTEN    /    FRÜHJAHR    /    0{p.n}", 9, BOLD, "white")
        p.text(80, 360, title, 22, BOLD, "white")
        p.para(430, info, size=14, font="Times-Bold")
        p.para(
            484,
            [
                "Wir stellen Bänke und Tische auf der Rasenfläche auf. Wer beim Aufbau helfen möchte, trägt sich bitte in die Liste am schwarzen Brett ein. Kuchen und Salate können am Veranstaltungstag im Vereinsheim abgegeben werden.",
                "Bitte beachtet den Wechsel der Umkleiden. Die Gruppen sammeln sich vor dem Seiteneingang und gehen gemeinsam mit der Übungsleitung in die Halle. Straßenschuhe bleiben im Eingangsbereich.",
                "Die Tagesordnung hängt im Vereinsheim aus. Bitte reicht Ergänzungen schriftlich bei der Geschäftsstelle ein. Für die Anwesenheitsliste bringt ihr bitte euren Mitgliedsausweis mit.",
                "Für den Einzug verwenden wir die hinterlegte Bankverbindung. Bei einer Änderung bitten wir um ein neues Mandat. Die Beitragsübersicht wird getrennt für die jeweiligen Mitgliedsgruppen ausgestellt.",
                "Das Vereinsbüro bleibt in der zweiten Ferienwoche geschlossen. Nachrichten können über den Briefkasten am Haupteingang abgegeben werden. Die Bearbeitung erfolgt nach Wiederaufnahme des Betriebs.",
                "Wir suchen Unterstützung am Getränkestand, bei der Betreuung der Spielstationen und beim Abbau. Auch für einzelne Schichten sind Anmeldungen willkommen. Sprecht dazu eure Abteilungsleitung an.",
            ][p.n - 1],
            size=11.4,
            font="Times-Roman",
            width=449,
        )
        p.rule(608, color=p.color)
        p.text(62, 637, "Aus der Geschäftsstelle", 11, BOLD, p.color)
        p.para(664, contact, size=10)
    else:
        p.para(297, body.removesuffix("\nIhre Geschäftsstelle").replace("\n", "\n\n"))
        p.para(
            443,
            "Bitte komm in Begleitung eines Elternteils. Leihmaterial ist vor Ort vorhanden. Melde dich vor Beginn der Stunde am Empfang und bring die unterschriebene Einverständniserklärung mit."
            if d.key == "trial"
            else "Bitte geben Sie den Mitgliedsausweis nach Ablauf der Mitgliedschaft in der Geschäftsstelle zurück. Dieses Schreiben bezieht sich ausschließlich auf die oben genannte Mitgliedsnummer.",
        )
        p.text(62, 563, "Mit sportlichen Grüßen", 10)
        p.signature(65, 606, "S. Hagedorn" if d.key == "exit" else "L. Kramer")
        p.text(62, 629, p.office.department, 9)


def utility(p: Page, body):
    key = p.doc.key
    if key.startswith("power"):
        electricity(p, body)
    elif key.startswith("meter"):
        equipment, reading, seal = body.splitlines()
        p.text(62, 301, "Messstelle  /  " + ", ".join(HOME), 10, BOLD)
        p.para(341, equipment, size=12)
        p.table(
            371,
            [204, 176, 100],
            [
                ("Prüfschritt", "Erfassung", "Kürzel"),
                ("Zählwerk 1.8.0", reading.split(": ")[1], "HT"),
                ("Zustand der Plombe", seal.split(": ")[1], "Sichtprüfung"),
            ],
            height=33,
        )
        p.text(62, 514, "Bemerkungen des Außendienstes", 10, BOLD)
        for y in (551, 580, 609):
            p.rule(y)
        p.signature(321, 679, "M. Busch" if key == "meterA" else "E. Wahl")
        p.rule(692, 313, 542)
        p.text(313, 708, "Unterschrift / Ablesedienst", 8)
    elif key == "advance":
        p.para(305, body.splitlines()[-1])
        p.table(
            365,
            [120] * 4,
            [
                ("Fälligkeit", "Abschlag", "Fälligkeit", "Abschlag"),
                *(
                    (f"01.{i:02}.2026", "95,00 EUR", f"01.{i + 5:02}.2026", "95,00 EUR")
                    for i in range(3, 8)
                ),
            ],
            right=(1, 3),
        )
        p.para(
            561,
            "Bei einer Überweisung geben Sie bitte Ihre Vertragsnummer an. Alle Abschläge werden in der nächsten Jahresrechnung mit den tatsächlichen Verbrauchskosten verrechnet.",
        )
        p.text(62, 657, "Ihre Stromversorgung Leinefeld", 10, BOLD)
    else:
        p.para(305, "Sehr geehrte Frau Bergmann,")
        p.para(
            340,
            "für die Stromlieferung an Ihrer Verbrauchsstelle "
            + ", ".join(HOME)
            + " gelten die nachstehenden Konditionen. Sämtliche Preise verstehen sich inklusive Umsatzsteuer.",
        )
        contract = key == "contract"
        p.table(
            414,
            [216, 264],
            [
                ("Tarifbestandteil", "Vereinbarung"),
                ("Wirksam ab", "01.01.2024" if contract else "01.01.2025"),
                ("Arbeitspreis", "30,00 Cent je kWh" if contract else "32,00 Cent je kWh"),
                ("Grundpreis pro Jahr", "120,00 EUR" if contract else "116,00 EUR"),
            ],
            height=28,
        )
        p.para(
            573,
            "Lieferbeginn: 01.01.2024. Die Belieferung erfolgt über den Zähler Z-151."
            if contract
            else "Dieser Nachtrag ersetzt die bisherige Preisvereinbarung. Die übrigen Vertragsbedingungen gelten unverändert weiter.",
        )
        p.para(
            639,
            "Bitte legen Sie dieses Schreiben zu Ihren Vertragsunterlagen. Unser Kundenservice beantwortet Ihre Fragen zu den einzelnen Preisbestandteilen.",
        )
        p.text(62, 711, "Ihre Stromversorgung Leinefeld", 10, BOLD)


def letter(p: Page, body):
    d = p.doc
    if d.key == "cancel":
        p.text(542, 72, d.issuer, 15, "Times-Bold", right=True)
        p.text(542, 90, ", ".join(HOME), 10, "Times-Roman", right=True)
        p.address()
        p.text(542, 269, "Hannover, " + d.date, 11, "Times-Roman", right=True)
        p.text(62, 317, d.subject, 14, "Times-Bold")
        p.text(62, 364, "Sehr geehrte Damen und Herren,", 12, "Times-Roman")
        p.para(405, body.splitlines()[1], font="Times-Roman", size=12, width=437)
        p.para(
            482,
            "Bitte sehen Sie nach Beendigung des Vertrages von weiteren Abbuchungen ab. Vielen Dank für die gemeinsame Zeit im Verein.",
            font="Times-Roman",
            size=12,
            width=437,
        )
        p.text(62, 579, "Mit freundlichen Grüßen", 12, "Times-Roman")
        p.signature(65, 630, "Julia Bergmann")
        p.text(62, 650, d.issuer, 11, "Times-Roman")
        p.folio()
        return
    if d.key == "coverage":
        p.text(62, 303, "Kfz-Versicherung   /   Teilkasko", 11, BOLD)
        p.para(343, "Sehr geehrter Herr Bergmann,")
        p.para(380, body.splitlines()[1])
        p.para(
            452,
            "Die Prüfung der eingereichten Unterlagen ist damit abgeschlossen. Die Überweisung erfolgt unter Angabe der oben genannten Schadennummer an die uns bekannte Bankverbindung.",
        )
        p.para(
            527,
            "Bitte informieren Sie uns, falls Sie weitere Rechnungen zu diesem Schaden erhalten. Wir ordnen Ihre Unterlagen anhand der Schadennummer der richtigen Akte zu.",
        )
        p.text(62, 626, "Freundliche Grüße aus Hannover", 10)
        p.text(62, 651, "Team Kraftfahrtschäden", 10, BOLD)
    else:
        p.para(
            305,
            "Sehr geehrte Frau Bergmann, sehr geehrter Herr Bergmann,",
            size=12,
            font="Times-Roman",
        )
        p.para(
            345,
            "auf Grundlage Ihrer Belege haben wir die gemeinsame Veranlagung vorbereitet. Nach unserer Berechnung ergibt sich folgendes vorläufiges Ergebnis:",
            size=12,
            font="Times-Roman",
        )
        p.table(
            415,
            [225, 123, 132],
            [
                ("Steuerart", "Jahr", "Prognose"),
                ("Einkommensteuer · Erstattung", d.subject[-4:], money(amount(body))),
            ],
            right=(2,),
            height=31,
        )
        p.para(
            528,
            "Die Berechnung steht unter dem Vorbehalt der Prüfung durch die Steuerstelle. Bitte lassen Sie uns den Bescheid nach Erhalt vollständig zukommen, damit wir Abweichungen für Sie prüfen können.",
            size=12,
            font="Times-Roman",
        )
        p.text(62, 633, "Mit freundlichen Grüßen", 11, "Times-Roman")
        p.signature(65, 673, "A. Rehberg")
        p.text(62, 698, "Steuerberaterin", 9)


def layout(p: Page):
    body = p.doc.pages[p.n - 1]
    domain = p.office.domain
    if domain == "musterbezirk":
        return assessment(p, body)
    if domain == "wiesenbank":
        return booking(p, body)
    if domain == "bergmann":
        return letter(p, body)
    p.letterhead()
    if domain == "kiesweg":
        garage(p, body)
    elif domain == "leinefeld":
        utility(p, body)
    elif domain in {"nordhang", "tsv-linden", "schwimmen-h"}:
        club(p, body)
    else:
        letter(p, body)
    p.footer()
