"""Synthetic model output and the paragraphs that should survive validation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    group: str
    name: str
    excerpts: tuple[str, ...]
    paragraphs: tuple[dict, ...]
    # Each retained statement needs its own ordered list of supporting source IDs.
    expected: tuple[tuple[str, tuple[int, ...]], ...]


def paragraph(text, *sources):
    return {"text": text, "sources": [{"id": sid, "quote": quote} for sid, quote in sources]}


def single(group, name, source, claim, accept, *, quote=None):
    item = paragraph(claim, (1, source if quote is None else quote))
    return Case(group, name, (source,), (item,), ((claim, (1,)),) if accept else ())


def dates():
    # The century is explicit without giving the validator the four-digit target year.
    short = "Termine im Zeitraum 2000 bis 2099. Sitzung am 04.12.26."
    long = "Sitzung am 04.12.2026."
    multiple = "Sitzung am 04.12.2026. Abholung am 18.03.2025."
    ambiguous = "Historisches Archiv. Sitzung am 04.12.26."
    for name, source, date, accept in [
        ("short-exact", short, "04.12.26", True),
        ("expand-century", short, "04.12.2026", True),
        ("unpadded-day", short, "4.12.2026", True),
        ("month-name", short, "4. Dezember 2026", True),
        ("iso", short, "2026-12-04", True),
        ("contract-year", long, "04.12.26", True),
        ("long-exact", long, "04.12.2026", True),
        ("long-month-name", long, "4. Dezember 2026", True),
        ("long-iso", long, "2026-12-04", True),
        ("swap-short", short, "12.04.26", False),
        ("swap-long", long, "12.04.2026", False),
        ("swap-iso", long, "2026-04-12", False),
        ("wrong-month-name", long, "4. April 2026", False),
        ("wrong-year", short, "04.12.27", False),
        ("wrong-century", short, "04.12.1926", False),
        ("multiple-exact", multiple, "04.12.2026", True),
        ("borrow-day", multiple, "18.12.2026", False),
        ("borrow-year", multiple, "04.12.2025", False),
        ("other-event", multiple, "18.03.2025", False),
        ("ambiguous-preserved", ambiguous, "04.12.26", True),
        ("ambiguous-expanded", ambiguous, "04.12.2026", False),
        ("ambiguous-historical", ambiguous, "04.12.1926", False),
        ("unrelated-years", ambiguous + " Katalogausgaben 1926 und 2026.", "04.12.2026", False),
    ]:
        yield single("dates", name, source, f"Die Sitzung war am {date}.", accept)


def quotes():
    amount = "Gesamtbetrag 493,00 EUR."
    person = "Julia Bergmann ist Mitglied."
    status = "Die Zahlung ist nicht eingegangen."
    # Only the quote varies. Each pair also has a verbatim control with the same claim.
    for name, source, quote, accept in [
        ("thousands", "Gesamtbetrag 1.234,50 EUR.", "Gesamtbetrag 1234,50 EUR.", True),
        ("currency", amount, "Gesamtbetrag 493,00 €.", True),
        ("currency-space", "Gesamtbetrag 493,00€.", "Gesamtbetrag 493,00 €.", True),
        ("quotation-marks", "Vermerk „bezahlt“ erfasst.", 'Vermerk "bezahlt" erfasst.', True),
        ("line-break", "Rechnung vollständig\nbezahlt.", "Rechnung vollständig bezahlt.", True),
        ("hyphenation", "Mitgliedsbei-\ntrag eingezogen.", "Mitgliedsbeitrag eingezogen.", True),
        ("nonbreaking-space", "Gesamtbetrag 493,00\u00a0EUR.", amount, True),
        ("date", "Sitzung am 04.12.2026.", "Sitzung am 4. Dezember 2026.", True),
        ("ocr-spacing", "Gesamtbetrag:493,00EUR.", "Gesamtbetrag: 493,00 EUR.", True),
        ("case", person, "JULIA BERGMANN IST MITGLIED.", True),
        ("changed-digit", "Kundennummer KL-8325.", "Kundennummer KL-8326.", False),
        ("changed-amount", amount, "Gesamtbetrag 439,00 EUR.", False),
        ("changed-cents", amount, "Gesamtbetrag 493,01 EUR.", False),
        ("decimal-shift", amount, "Gesamtbetrag 49,30 EUR.", False),
        ("changed-person", person, "Thomas Bergmann ist Mitglied.", False),
        ("deleted-negation", status, "Die Zahlung ist eingegangen.", False),
        ("inserted-negation", person, "Julia Bergmann ist nicht Mitglied.", False),
        ("invented", amount, "Die Lieferung wurde bestätigt.", False),
        ("swapped-date", "Sitzung am 04.12.2026.", "Sitzung am 12.04.2026.", False),
        ("ocr-digit-substitution", amount, "Gesamtbetrag 493,OO EUR.", False),
    ]:
        yield single("quotes", name + "-exact", source, source, True)
        yield single("quotes", name, source, source, accept, quote=quote)


def claims():
    # The excerpt contains the amount, but the exact quote contradicts the claim.
    source = "Gesamtbetrag 1.234,50 EUR. Zahlung noch offen."
    yield single(
        "claims", "open", source, "Die Zahlung ist noch offen.", True, quote="Zahlung noch offen."
    )
    yield single(
        "claims",
        "contradiction",
        source,
        "Bezahlt wurden 1.234,50 EUR.",
        False,
        quote="Zahlung noch offen.",
    )
    for name, source, claim in [
        ("wrong-amount", "Gezahlt wurden 493,00 EUR.", "Gezahlt wurden 439,00 EUR."),
        ("wrong-cents", "Gezahlt wurden 493,00 EUR.", "Gezahlt wurden 493,01 EUR."),
        ("wrong-person", "Julia Bergmann ist Mitglied.", "Thomas Bergmann ist Mitglied."),
        ("negation", "Die Zahlung ist nicht eingegangen.", "Die Zahlung ist eingegangen."),
    ]:
        yield single("claims", name, source, claim, False)


def completeness():
    people = (
        "Thomas ist Mitglied.",
        "Julia ist Mitglied. Beitrag 493,00 EUR.",
        "Leon ist Mitglied.",
    )
    thomas = paragraph(people[0], (1, people[0]))
    julia = paragraph("Julia ist Mitglied.", (2, people[1]))
    leon = paragraph(people[2], (3, people[2]))
    formatted = (2, "Julia ist Mitglied. Beitrag 493,00 €.")
    invented = (2, "Emma ist Mitglied.")
    full = ((people[0], (1,)), ("Julia ist Mitglied.", (2,)), (people[2], (3,)))
    yield Case("completeness", "separate-exact", people, (thomas, julia, leon), full)
    yield Case(
        "completeness",
        "middle-format",
        people,
        (thomas, paragraph("Julia ist Mitglied.", formatted), leon),
        full,
    )
    yield Case(
        "completeness",
        "middle-unsupported",
        people,
        (thomas, paragraph("Emma ist Mitglied.", invented), leon),
        (full[0], full[2]),
    )
    yield Case(
        "completeness",
        "middle-wrong-number",
        people,
        (thomas, paragraph("Julia zahlt 439,00 EUR.", (2, people[1])), leon),
        (full[0], full[2]),
    )

    text = "Thomas, Julia und Leon sind Mitglieder."
    for name, middle in [("list-exact", (2, people[1])), ("list-format", formatted)]:
        item = paragraph(text, (1, people[0]), middle, (3, people[2]))
        yield Case("completeness", name, people, (item,), ((text, (1, 2, 3)),))

    # An invalid extra citation cannot erase an independently supported statement.
    redundant = paragraph(people[0], (1, people[0]), invented)
    yield Case("completeness", "redundant-invalid", people, (redundant,), (full[0],))
    # Conversely, dropping the bad citation alone would publish an unsupported name.
    mixed = paragraph("Thomas und Emma sind Mitglieder.", (1, people[0]), invented)
    yield Case("completeness", "inseparable-unsupported", people, (mixed,), ())
    yield Case("completeness", "unrelated-survives", people, (mixed, leon), (full[2],))
    yield Case(
        "completeness", "none-supported", people, (paragraph("Emma ist Mitglied.", invented),), ()
    )

    documents = ("Rechnung liegt vor.", "Gutschrift über 493,00 EUR liegt vor.")
    first = paragraph(documents[0], (1, documents[0]))
    second = paragraph("Gutschrift liegt vor.", (2, "Gutschrift über 493,00 € liegt vor."))
    yield Case(
        "completeness",
        "two-documents",
        documents,
        (first, second),
        ((documents[0], (1,)), ("Gutschrift liegt vor.", (2,))),
    )


def cases():
    return [*dates(), *quotes(), *claims(), *completeness()]
