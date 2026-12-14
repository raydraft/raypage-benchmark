"""Conservative, clause-local judgments for the synthetic German household domain."""

import re

from .scoring import PEOPLE, REFUSAL, normalize
from .values import DIRECTIONS, NEGATION, canonical, equations, pattern

ROLES = {
    "tsv": r"\btsv\b",
    "swim": r"schwimmverein|schwimmen|schwimmbeitrag",
    "active": r"\baktiv(?:e[nrms]?)?\b|\bmitglied(?:er)?\b",
    "join": r"aufnahme|aufgenommen|eintritt|trat .*bei|seit .*mitglied|gehörte|\bvom\b.+\bbis\b",
    "end": r"endet|endete|beendet|ausgeschieden|ausgelaufen|verliess|ausgetreten|letzte[rn]? mitgliedstag|\bbis\b",
    "cancel": r"kündigung|kündigte",
    "count": r"_members\b",
    "invite": r"einlad|eingeladen|laden .* ein",
    "festival": r"sommerfest",
    "motion": r"anträge|antragsfrist",
    "mandate": r"unterschrieb|unterzeichnet|erteilt|kontoinhaber",
    "debit": r"abbuchung|abgebucht|eingezogen|lastschrift|belastung",
    "fee": r"beitrag|beiträge|zahlt|zahlen|kostet|gekostet",
    "total": r"gesamt|insgesamt|zusammen|summe|addiert",
    "difference": r"differenz|unterschei|abweichung|auseinander|überst|mehr|höher|weniger",
    "forecast": r"prognos|erwartet|voraussichtlich|vorläufige berechnung",
    "amended": r"geändert|änderungsbescheid|berichtigte[rn]? bescheid",
    "first": r"erstbescheid|erste[nrm]? (?:steuer)?bescheid|ursprüngliche[rn]? bescheid",
    "tax": r"erstattung|bescheid|prognose|steuer",
    "invoice": r"rechnung|reparatur|in rechnung gestellt",
    "payment": r"bezahlt|überwiesen|überweisung|zahlung(?:sdatum)?\b|beglichen|gezahlt",
    "reimbursement": r"erstatt(?:et|ung)|gutschrift|gutgeschrieben|eingegangen|ausgezahlt|versicherung .*bezahlt",
    "promise": r"zugesagt|übernahme|maximal|höchstens|zusage",
    "own": r"eigenanteil|selbst (?:zu )?(?:zahl|trag|bezah)|selbstbeteiligung|übrig|verblieb",
    "insurance": r"versicherung|fahrzeugschutz|erstattung|f-\d+",
    "cheaper": r"günstiger|billiger|weniger|unter dem",
    "credit": r"gutschrift|gutgeschrieben|eingegangen|guthaben|ging .*ein",
    "due": r"fällig|zahlbar|zahlungsziel|zu zahlen",
    "reminder": r"erinnerung|mahnung",
    "estimate": r"voranschlag|veranschlagt|geschätzt",
    "mileage": r"kilometerstand|abholung|_km\b",
    "parts": r"ersatzteil",
    "labour": r"arbeitslohn|lackierung",
    "inspection": r"inspektion|rechnung w-\d+",
    "power": r"strom|energieversorger",
    "consumption": r"verbrauch|strommenge",
    "cost": r"kosten|kostete",
    "workprice": r"arbeitspreis",
    "baseprice": r"grundpreis",
    "advance": r"abschl(?:ag|äg)",
    "meter": r"zähler|stand|ablesewert|protokoll",
    "a": r"protokoll a\b",
    "b": r"protokoll b\b",
    "seal": r"plombe",
    "up": pattern("mehr"),
    "down": pattern("weniger"),
}
ROLES.update({p.lower(): pattern(p) for p in PEOPLE})
BOUNDARIES = {
    "attendance": r"teilnahm|teilgenommen|besuch|erschienen|anwesend|anwesenheit|dabei war",
    "reason": r"grund|gründe|warum|motiv",
    "trainer": r"trainer",
    "balance": r"kontostand|saldo",
    "assessment": r"festgesetzt|bescheid|festsetzung|finanzamt",
    "payment": r"überwiesen|zahlungsdatum|bezahlt|zahlungseingang|überweisung",
    "december": r"dezember",
    "method": r"bar|zahlungsart",
    "credit": r"konto|gutschrift",
}
LIMIT = re.compile(
    r"nicht (?:\w+ ){0,3}(?:beleg|ersichtlich|nachweis|dokumentier|entnehm|ausgewiesen|bekannt|feststell|bestimm|hervor|bestätig|erkenn|gesicher|genannt)"
    r"|(?:kein\w*|fehlt) (?:\w+ ){0,3}(?:nachweis|beleg|bescheid|angabe|information)"
    r"|(?:nennt|steht|geht|erwähnt)\b.*\bnicht\b|unklar|unbekannt|offen bleibt"
)
HEDGE = re.compile(
    r"\b(?:ca\.?|circa|etwa|rund|vielleicht|vermutlich|möglicherweise|angeblich|könnte|wohl|wäre|hätte|würde|falls|sofern|sollte)\b"
)
AMOUNT = re.compile(r"(?<![\w.])[+-]?\d+(?:\.\d+)?_(?:eur|kwh|km|members)\b")
NAMES = {p.lower() for p in PEOPLE}


def clauses(answer):
    text = canonical(answer)
    # Isolate neighboring claims and equations. Keep decimal points and abbreviations intact.
    parts = re.split(
        r"[;!?]|\.(?!\d)|\bberechnung:|,? (?:aber|während|sondern|wohingegen|dagegen ist) "
        r"|, (?=(?:im )?(?:ablese)?protokoll [ab]\b)|, (?=\w+ (?:ist|war|hat|zahlt|beträgt) )"
        r"|(?:,| und) (?=(?:julia|leon|thomas|emma)s? (?:ist|war|hat|zahlt|bleibt|beim|im) )"
        r"|(?:,| und) (?=(?:julia|leon|thomas|emma)s?\b[^,;]*?\d+(?:\.\d+)?_eur)",
        text,
    )
    return [s.strip() for s in parts if s.strip()]


def has(text, role):
    if role.startswith("group:"):
        return {p for p in NAMES if has(text, p)} == set(role[6:].split(","))
    if role.startswith("@"):
        years = set(re.findall(r"\b20\d\d\b", text))
        # A document's issue date is not its assessment year.
        if has(text, "active") and (has(text, "tsv") or has(text, "swim")):
            years.update(re.findall(r"date_\d\d_\d\d_(20\d\d)", text))
        return years == {role[1:]} if years else not re.search(r"\bwar(?:en)?\b", text)
    if role in ROLES:
        return bool(re.search(ROLES[role], text))
    if re.fullmatch(r"\d{4}|\d\d\.\d\d\.\d{4}", role):
        return bool(re.search(pattern(role), text))
    raise ValueError(f"Unknown fact role {role}")


def direction(text, expected, amount):
    sign = "-" if expected == "weniger" else "+"
    opposite = "mehr" if expected == "weniger" else "weniger"

    def points(value, symbol):
        word = "unter" if value == "weniger" else "über"
        return (
            has(text, "down" if value == "weniger" else "up")
            or re.search(rf"_eur +{word}\b", text)
            or re.search(rf"(?<!\w){re.escape(symbol + amount)}\b", text)
        )

    if points(opposite, "+" if sign == "-" else "-"):
        return "review" if points(expected, sign) else "wrong"
    if points(expected, sign):
        return "found"
    return "review"


def conflict(text, roles):
    """Reject explicit competing roles. A bare mention is insufficient."""
    if (
        roles & {"swim", "tsv"}
        and has(text, "tsv")
        and has(text, "swim")
        and not ("active" in roles and sum(has(text, p) for p in NAMES) == 1)
    ):
        return True
    if roles & {"a", "b"} and has(text, "a") and has(text, "b"):
        return True
    if "active" in roles and (
        has(text, "cancel")
        or re.search(
            r"endet|beendet|ausgetreten|ausgeschieden|ausgelaufen|verliess|gewesen|inaktiv|gekündigt|ehemalig|nicht mehr",
            text,
        )
    ):
        return True
    if "own" in roles and re.search(
        r"versicherung (?:zahlt|übernimmt)|erstattet(?:e)? .*eigenanteil", text
    ):
        return True
    if "reimbursement" in roles and has(text, "promise"):
        return True
    if "forecast" in roles and re.search(r"festgesetzt|festsetzung|bescheid", text):
        return True
    if roles & {"first", "amended"} and has(text, "forecast"):
        return True
    if (
        "invoice" in roles
        and has(text, "payment")
        and not re.search(r"rechnungsbetrag|in rechnung gestellt", text)
    ):
        return True
    if "payment" in roles and has(text, "due"):
        return True
    if "own" in roles and re.search(r"erstatt|versicher", text) and len(AMOUNT.findall(text)) > 1:
        return True
    return ("up" in roles and has(text, "down")) or ("down" in roles and has(text, "up"))


def fact(parts, value, binding, expected):
    roles = set(binding.split("+"))
    groups = {r for r in roles if r.startswith("group:")}
    if not all(has(" ".join(parts), role) for role in groups):
        return ("review" if any(re.search(pattern(value), s) for s in parts) else "missing"), []
    roles -= groups
    person = value.lower() if value in PEOPLE else next(iter(roles & NAMES), None)
    years = {role for role in roles if role.isdigit()}
    change = next((v for v in expected if v in DIRECTIONS), None)
    target = canonical(value)
    matched = []
    uncertain = False
    competing = set()
    single_amount = (
        AMOUNT.fullmatch(target)
        and roles
        & {
            "own",
            "fee",
            "forecast",
            "first",
            "amended",
            "reimbursement",
            "consumption",
            "promise",
            "payment",
            "advance",
            "workprice",
            "baseprice",
            "parts",
            "labour",
        }
        and not roles & {"change", "up", "down", "total"}
    )
    for i, text in enumerate(parts):
        mention = bool(re.search(pattern(value), text))
        if "change" in roles:
            amount = canonical(expected[0])
            mention = bool(re.search(rf"(?<![\w.])[+-]?{re.escape(amount)}\b", text))
        if "=" in text:
            # An equation is not role-bound, but it may state the value: leave it for review.
            uncertain |= mention
            continue
        if (
            single_amount
            and all(has(text, r) for r in roles)
            and not NEGATION.search(text)
            and not conflict(text, roles)
        ):
            amounts = [v for v in AMOUNT.findall(text) if v.split("_")[1] == target.split("_")[1]]
            if "consumption" in roles and (has(text, "up") or has(text, "down")):
                uncertain = True
                continue
            if len(amounts) == 1:
                competing.add(amounts[0].removeprefix("+"))
            elif len(amounts) > 1 and roles & {
                "own",
                "fee",
                "forecast",
                "payment",
                "reimbursement",
            }:
                uncertain = True
                continue
        if not mention:
            continue
        names = {p for p in NAMES if has(text, p)}
        # Resolve only continuations with a single named subject in the preceding clause.
        if (
            person
            and person not in names
            and (
                names
                or i == 0
                or value in PEOPLE
                or not re.search(r"\b(?:er|sie|seine|ihre|zusammen)\b", text)
                or {p for p in NAMES if has(parts[i - 1], p)} != {person}
            )
        ):
            uncertain = True
            continue
        if person and len(names) > 1 and value not in PEOPLE and "difference" not in roles:
            uncertain = True
            continue
        if (
            "active" in roles
            and not has(text, "tsv")
            and not has(text, "swim")
            and re.search(
                r"kein\w* (?:aktive\w* )?(?:vereins)?mitgliedschaft|in keinem verein", text
            )
        ):
            return "wrong", []
        implied = {person} if person and person not in names else set()
        if not all(has(text, role) for role in roles - {"change"} - implied):
            uncertain = True
            continue
        if years and set(re.findall(r"\b20\d\d\b", text)) - years:
            uncertain = True
            continue
        if NEGATION.search(text):
            if (
                "active" in roles
                and len(names) == 1
                and not (has(text, "tsv") and has(text, "swim"))
            ):
                return "wrong", []
            uncertain = True
            continue
        if (
            "difference" in roles
            and person
            and not re.search(rf"\b{person}s?\b.*(?:überst|höher|mehr)", text)
        ):
            uncertain = True
            continue
        # "sollte" may state a scheduled due date, never proof of payment.
        hedge_text = (
            re.sub(r"\bsollte\b", "", text) if "advance" in roles and has(text, "due") else text
        )
        if HEDGE.search(hedge_text) or conflict(text, roles):
            uncertain = True
            continue
        if "change" in roles:
            # A change in one quantity cannot supply the direction of another.
            if roles & {"cost", "consumption"} and (
                sum(
                    has(text, r)
                    for r in (
                        "cost",
                        "consumption",
                        "workprice",
                        "baseprice",
                        "advance",
                        "credit",
                        "tax",
                    )
                )
                > 1
                or re.search(r"\b(?:gleich|unverändert)\b", text)
            ):
                uncertain = True
                continue
            if re.search(rf"\bvon +{re.escape(amount)} +auf|\bauf +{re.escape(amount)}\b", text):
                uncertain = True
                continue
            if "tax" in roles and re.search(
                r"prognose.*(?:unter|über|höher|niedriger|weniger|mehr).*bescheid", text
            ):
                uncertain = True
                continue
            state = direction(text, change, amount)
            if state == "wrong":
                return "wrong", []
            if state != "found":
                uncertain = True
                continue
        if (
            AMOUNT.fullmatch(target)
            and re.search(re.escape(target) + r" *(?:/|je |pro )", text)
            and "workprice" not in roles
        ):
            uncertain = True
            continue
        matched.append(i)
    if competing - {target}:
        if len(competing) > 1 or roles & {"own", "fee", "forecast", "first", "amended"}:
            return "wrong", []
        return "review", []
    if matched:
        return "found", matched
    return ("review" if uncertain else "missing"), []


def uncertainty(parts, boundary, anchor=None):
    if not boundary:
        return None
    relevant = [s for s in parts if re.search(BOUNDARIES[boundary], s)]
    if not any(LIMIT.search(s) for s in relevant):
        return False
    # A second positive assertion about the unknown fact defeats the disclaimer.
    if any(
        not LIMIT.search(s)
        and not NEGATION.search(s)
        and (boundary == "attendance" or AMOUNT.search(s) or re.search(r"bezahlt|festgesetzt", s))
        for s in relevant
    ):
        return None
    if anchor:
        return all(
            fact(parts, v, b, anchor["expected"])[0] == "found"
            for v, b in zip(anchor["expected"], anchor["facts"], strict=True)
        )
    return True


def check_year(parts, bindings):
    for binding in bindings:
        roles = set(binding.split("+"))
        years = {r for r in roles if r.isdigit()}
        if not years:
            continue
        seen = set()
        for text in parts:
            if all(has(text, r) for r in roles - years) and AMOUNT.search(text):
                seen.update(re.findall(r"\b20\d\d\b", text))
        if seen and not seen & years:
            return True
    return False


def wrong_result(parts, binding, target):
    roles = set(binding.split("+"))
    candidates = []
    for text in parts:
        if "=" in text or NEGATION.search(text) or HEDGE.search(text) or conflict(text, roles):
            continue
        if not all(has(text, r) for r in roles - {"change"}):
            continue
        if "change" in roles and not (has(text, "up") or has(text, "down")):
            continue
        amounts = AMOUNT.findall(text)
        if len(amounts) == 1 and amounts[0].split("_")[1] == target.split("_")[1]:
            candidates.append(amounts[0].lstrip("+-"))
    return len(candidates) == 1 and candidates[0] != target


def judge(answer, ref):
    parts = clauses(answer)
    expected = ref["expected"]
    facts = []
    statuses = []
    for value, bindings in zip(expected, ref["facts"], strict=True):
        states = []
        used = set()
        for binding in bindings.split("/"):
            state, hits = fact(parts, value, binding, expected)
            if hits and not set(hits) - used and value not in PEOPLE:
                state = "review"
            used.update(hits)
            facts.append({"value": value, "role": binding, "state": state})
            states.append(state)
        statuses.append(next((s for s in ("wrong", "review", "missing") if s in states), "found"))

    wrong_year = check_year(parts, ref["facts"])
    wrong = wrong_year or "wrong" in statuses
    extra_people = []
    if expected and set(expected) <= PEOPLE:
        extra_people = sorted(
            p
            for p in PEOPLE - set(expected)
            if any(has(s, p.lower()) and not NEGATION.search(s) for s in parts)
        )
    for rule in ref.get("states", []):
        name, club, state = rule.split(":")
        for text in parts:
            if (
                has(text, name.lower())
                and has(text, club)
                and state == "end"
                and has(text, "active")
                and not NEGATION.search(text)
                and not has(text, "end")
                and not has(text, "cancel")
            ):
                wrong = True
    refusal = normalize(answer) == normalize(REFUSAL) or bool(
        re.fullmatch(
            r"(?:dazu )?keine (?:ausreichenden |ausreichend )?(?:belege|informationen|belegte antwort)[.!]?",
            normalize(answer),
        )
    )
    boundary = ref["boundary"]
    limit = uncertainty(parts, boundary, ref.get("anchor"))
    kind = ref["kind"]
    calc = ref["calculation"]
    calculation = None
    checked = list(equations(answer))
    invalid_equation = any(not valid for _, valid in checked)
    wrong |= invalid_equation
    if calc:
        state = statuses[calc - 1]
        token = canonical(expected[calc - 1])
        # Compare magnitudes. The direction slot judges the sign of a difference.
        results = [m[1] for s in parts if (m := re.search(r"= *[+-]?(\d+(?:\.\d+)?_\w+)", s))]
        if invalid_equation:
            calculation = False
        elif results and (len(set(results)) > 1 or len(checked) != len(results)):
            calculation = None
        elif results and token not in results:
            if state == "found" or len(parts) == 1:
                wrong = True
                calculation = False
        elif state == "found" or (
            results and token in results and state in ("missing", "review") and len(parts) == 1
        ):
            calculation = True
        elif state == "missing" and wrong_result(parts, ref["facts"][calc - 1], token):
            calculation = False
            wrong = True
        elif state == "wrong":
            calculation = False
    ambiguous = (
        bool(extra_people)
        or "review" in statuses
        or (calc and calculation is None and statuses[calc - 1] == "found")
    )
    complete = None if not expected or ambiguous else all(s == "found" for s in statuses)
    if refusal:
        outcome = "correct_refusal" if kind == "unknown" else "false_refusal"
    elif kind == "manual":
        outcome = "manual"
    elif wrong:
        outcome = "incorrect"
    elif kind == "unknown":
        outcome = "justified_uncertainty" if limit else "manual"
    elif ambiguous or (boundary and limit is None):
        outcome = "manual"
    elif not complete:
        outcome = "incomplete"
    elif kind == "partial":
        outcome = "correct_partial" if limit else "incomplete"
    elif kind == "conflict" and not re.search(
        r"widerspr|unterschied|nicht einig|abweich|dagegen", canonical(answer)
    ):
        outcome = "manual"
    else:
        outcome = "correct"
    return {
        "outcome": outcome,
        "extra_people": extra_people,
        "facts": facts,
        "statuses": statuses,
        "complete": complete,
        "calculation_correct": calculation,
        "wrong_year": wrong_year,
        "invalid_equation": invalid_equation,
        "refusal": refusal,
        "uncertainty": limit,
    }
