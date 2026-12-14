"""Lossless German value normalization for scoring 2. No fuzzy text or float matches."""

import re
from datetime import date
from decimal import Decimal

from .scoring import normalize

MONTHS = [
    "januar",
    "februar",
    "märz",
    "april",
    "mai",
    "juni",
    "juli",
    "august",
    "september",
    "oktober",
    "november",
    "dezember",
]
WORDS = [
    "null",
    "eins",
    "zwei",
    "drei",
    "vier",
    "fünf",
    "sechs",
    "sieben",
    "acht",
    "neun",
    "zehn",
    "elf",
    "zwölf",
    "dreizehn",
    "vierzehn",
    "fünfzehn",
    "sechzehn",
    "siebzehn",
    "achtzehn",
    "neunzehn",
    "zwanzig",
]
UNITS = {
    "€": "eur",
    "euro": "eur",
    "eur": "eur",
    "cent": "ct",
    "ct": "ct",
    "kilowattstunden": "kwh",
    "kilowattstunde": "kwh",
    "kwh": "kwh",
    "kilometer": "km",
    "km": "km",
    "mitgliedschaft": "members",
    "mitgliedschaften": "members",
}
NUMBER = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{1,3}(?:,\d{3})+\.\d{1,2}|\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
QUANTITY = re.compile(
    rf"(?<![\w.,+\-])(?P<sign>[+-]?) *(?:(?P<prefix>eur(?:o)?|€) *)?"
    rf"(?P<number>{NUMBER}|{'|'.join(WORDS)}|eine?)"
    rf" *(?:(?:aktive[nrs]? +)?(?:vereins)?(?P<unit>{'|'.join(UNITS)}))?(?!\w)"
)
DATES = re.compile(
    rf"(?<![\d.])(?:(\d{{4}})-(\d{{2}})-(\d{{2}})|(\d{{1,2}})\.(\d{{1,2}})\.(\d{{4}}|\d{{2}})"
    rf"|(\d{{1,2}})\. *({'|'.join(MONTHS)})(?: +(\d{{4}}))?)(?!\d)"
)
DIRECTIONS = {
    "mehr": r"mehr|höher|gestiegen|stieg(?:en)?|steigt|steigen|erhöht(?:e[n]?)?|zugenommen|teurer",
    "weniger": r"weniger|niedriger|geringer|gesunken|sank(?:en)?|sinkt|sinken|reduziert|gefallen|günstiger",
}
NEGATION = re.compile(r"\b(?:nicht|nie|weder|ohne|kein(?:e[nrms]?)?|keinerlei|unbelegt)\b")


def decimal(number):
    if number in WORDS:
        return Decimal(WORDS.index(number))
    if number in ("ein", "eine"):
        return Decimal(1)
    number = number.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", number):
        number = number.replace(".", "")
    elif "," in number and "." in number:
        number = number.replace(",", "")
    return Decimal(number.replace(",", "."))


def quantity(m):
    unit = m["unit"] or m["prefix"]
    if not unit:
        return m[0]
    if m["unit"] and m["prefix"] and UNITS[m["unit"]] != "eur":
        return " invalid_unit "
    value = decimal(m["number"])
    unit = UNITS[unit]
    if unit == "ct":
        value /= 100
        unit = "eur"
    return f" {m['sign']}{value.normalize():f}_{unit} "


def calendar(m):
    y, mo, d, day, month, year, named_day, name, named_year = m.groups()
    if name:
        day, month, year = named_day, MONTHS.index(name) + 1, named_year
    if y:
        day, month, year = d, mo, y
    if year and len(year) == 2:
        year = "20" + year  # This archive covers 21st-century events only.
    try:
        value = date(int(year or 2000), int(month), int(day))
    except ValueError:
        return " invalid_date "
    return value.strftime(" date_%d_%m" + ("_%Y " if year else " "))


def canonical(text):
    text = normalize(re.sub(r"\[\d+\]|\*\*", " ", text)).replace("−", "-")
    text = re.sub(r",[-–](?= *(?:eur|€))", ",00", text)
    text = re.sub(r"\be\. *v\.", "verein", text)
    text = re.sub(r"\b(nr|ca)\.", r"\1", text)
    text = DATES.sub(calendar, text)
    return normalize(QUANTITY.sub(quantity, text))


def pattern(value):
    token = canonical(value)
    if token in DIRECTIONS:
        return rf"\b(?:{DIRECTIONS[token]})(?:e[nmrs]?)?\b"
    if token in ("beschädigt", "intakt"):
        stem = "intakt|unversehrt" if token == "intakt" else token
        return rf"\b(?:{stem})(?:e[nmrs]?)?\b"
    if re.fullmatch("date_.._..", token):
        return rf"\b{token}(?:_\d{{4}})?\b"
    if token in ("julia", "leon", "emma", "thomas", "schwimmverein"):
        return rf"\b{token}s?\b"
    return r"(?<![\w.,-])" + re.escape(token) + r"(?!\w)"


def contains(text, value):
    """Positive mention in an isolated clause. Role binding is done in judgments."""
    clause = canonical(text)
    return bool(re.search(pattern(value), clause) and not NEGATION.search(clause))


def equations(answer):
    """Check explicit additions/subtractions exactly, inheriting a single result unit.

    Results may be negative. Expressions with a bare calendar year operand are labels, not sums.
    """
    text = normalize(answer.replace("−", "-"))
    number = rf"(?:{NUMBER})(?: *(?:eur(?:o)?|€|km|kwh|ct|cent))?"
    for m in re.finditer(
        rf"(?<![\w.,+-])({number}(?: *[+-] *{number})+) *= *(-? *{number})(?![\w.,]\d)", text
    ):
        if text[: m.start()].rstrip().endswith(("*", "×", "x", "/", "÷")):
            continue
        result = canonical(m[2])
        if "_" not in result:
            continue
        operands = [(sign, canonical(n)) for sign, n in re.findall(rf"([+-]?) *({number})", m[1])]
        if any(re.fullmatch(r"\d{4}", n) and 1900 <= int(n) <= 2100 for _, n in operands):
            continue
        unit = result.split("_")[-1]
        total = Decimal(0)
        for sign, normalized in operands:
            if "_" in normalized:
                value, dimension = normalized.split("_")
                if unit != dimension:
                    yield result, False
                    break
                term = Decimal(value)
            else:
                term = decimal(normalized)
            total += -term if sign == "-" else term
        else:
            yield result, total == Decimal(result.split("_")[0])
