"""Denominators, matched pairs and conversation statistics for offline evaluation."""

from collections import Counter, defaultdict

SUCCESS = {"correct", "correct_partial", "correct_refusal", "justified_uncertainty"}
ANSWERABLE = {"single", "multi"}


def rate(values, definition):
    values = list(values)
    yes = values.count(True)
    no = values.count(False)
    return {
        "numerator": yes,
        "denominator": yes + no,
        "unassessed": len(values) - yes - no,
        "definition": definition,
    }


def warnings(row, refusal):
    messages = set(row.get("warnings", []))
    numbers = "Eine Aussage mit nicht belegten Zahlen wurde ausgelassen."
    sources = "Eine Aussage mit nicht überprüfbarem Quellenbeleg wurde ausgelassen."
    known = messages & {numbers, sources}
    return {
        "category": (
            "both"
            if len(known) == 2
            else "numbers"
            if numbers in known
            else "sources"
            if sources in known
            else "unclassified"
            if messages
            else "none"
        ),
        "unclassified": bool(messages - known),
        "refusal_without_warning": refusal and not messages,
        "partially_discarded": bool(known and row.get("answer", "").strip() and not refusal),
    }


def measures(details):
    def per_turn(key, definition, select=lambda d: True):
        return rate((None if d["error"] else d[key] for d in details if select(d)), definition)

    def delivered(key, definition, select=lambda d: True):
        """Whether the user got it: a technical error counts as no."""
        return rate(
            (False if d["error"] else d[key] for d in details if select(d)),
            definition + " Technical errors count as failures.",
        )

    def behavior(outcome, definition, select=lambda d: True):
        return rate(
            (
                None if d["error"] or d["outcome"] == "manual" else d["outcome"] == outcome
                for d in details
                if select(d)
            ),
            definition,
        )

    rates = {
        "coverage": rate(
            (d["covered"] for d in details if d["kind"] in ANSWERABLE),
            "All bound values and a complete verified page set / single and multi turns, including technical failures."
            " Open turns have only unresolved values and could still be covered after manual review.",
        ),
        "success": rate(
            (d["success"] for d in details),
            "Content successes / all turns. Technical errors fail, open manual decisions are unassessed.",
        ),
        "errors": rate(
            (bool(d["error"]) for d in details),
            "Technical errors, including skipped follow-ups / all turns.",
        ),
        "covered_errors": rate(
            (d["outcome"] == "incorrect" for d in details if d["covered"]),
            "Detected content errors / technically covered turns. Coverage does not establish correctness.",
        ),
        "value_hits_all": rate(
            (s == "found" and not d["error"] for d in details for s in d["statuses"]),
            "Proven matches / all original value slots, including unresolved slots shown separately under value recall.",
        ),
        "value_recall": rate(
            (
                False if d["error"] else None if s == "review" else s == "found"
                for d in details
                for s in d["statuses"]
            ),
            "Role-bound matches / assessed original value slots, including missing, contradicted and unavailable slots.",
        ),
        "completeness": delivered(
            "complete",
            "All required fact bindings / assessable turns with value slots. Excludes behavior and evidence.",
            lambda d: d["expected"],
        ),
        "calculation": per_turn(
            "calculation_correct",
            "Correct final result / assessable calculation results. Missing or ambiguous results are unassessed.",
            lambda d: d["requires_calculation"],
        ),
        "documents": delivered(
            "all_documents",
            "At least one complete required document set / turns requiring evidence. Page numbers ignored for this measure.",
            lambda d: d["requires_evidence"],
        ),
        "pages": delivered(
            "referenced_pages",
            "Complete required page set with unambiguous markers / turns requiring evidence. Quote text checked separately.",
            lambda d: d["requires_evidence"],
        ),
        "verified_pages": delivered(
            "all_pages",
            "At least one complete verified page set / turns requiring evidence.",
            lambda d: d["requires_evidence"],
        ),
        "quotes": rate(
            (v["verified"] for d in details for v in d["quotes"]),
            "Marked quotes with every excerpt found on the extracted page / citations returned.",
        ),
        "original_quotes": rate(
            (v["original"] for d in details for v in d["quotes"]),
            "Verified quotes also found in original transcript / citations returned.",
        ),
        "false_refusals": per_turn(
            "refusal",
            "Full refusals / responses to tasks with a documented answer, including partial, conflict and manual tasks.",
            lambda d: d["kind"] != "unknown",
        ),
        "correct_refusals": per_turn(
            "refusal",
            "Full refusals / unknown-task responses. Justified uncertainty counted separately.",
            lambda d: d["kind"] == "unknown",
        ),
        "uncertainty": per_turn(
            "uncertainty",
            "Bounded uncertainty / responses with defined knowledge boundary, including full refusals.",
            lambda d: d["boundary"],
        ),
        "incorrect": behavior(
            "incorrect",
            "Explicit detected errors or contradictions / classified responses. Other errors may remain undetected.",
        ),
        "manual": rate(
            (d["outcome"] == "manual" for d in details if not d["error"]),
            "Open manual content decisions / returned responses. Adjudicated turns are decided.",
        ),
    }
    rates["coverage"]["open"] = sum(bool(d["coverage_open"]) for d in details)
    for key in (
        "numbers",
        "sources",
        "both",
        "unclassified",
        "refusal_without_warning",
        "partially_discarded",
    ):
        rates["warning_" + key] = rate(
            (
                d["warning"].get(key, d["warning"]["category"] == key)
                for d in details
                if not d["error"]
            ),
            "Observable "
            + key.replace("_", " ")
            + " / returned responses. Numbers and sources exclude both. Unknown warnings may overlap.",
        )
    return rates


def pairs(details, field):
    index = {d["id"]: d for d in details}
    counts = dict.fromkeys(
        ("both_pass", "both_fail", "original_only", "variant_only", "unassessed"), 0
    )
    weights = Counter()
    for d in details:
        if "variant_of" not in d:
            continue
        base = index[d["variant_of"]]
        a, b = base[field], d[field]
        if d["kind"] in ANSWERABLE:
            weights[base["id"]] += 1
            # A technical error is not covered, so it fails its side of the pair.
            state = (
                "unassessed"
                if a is None or b is None
                else "both_pass"
                if a and b
                else "original_only"
                if a
                else "variant_only"
                if b
                else "both_fail"
            )
            counts[state] += 1
        else:
            state = "outside_coverage"
        d[field + "_pair"] = state
    passed = counts["both_pass"]
    regressions = counts["original_only"]
    improved = counts["variant_only"]
    failed = counts["both_fail"]
    return {
        "counts": counts,
        "weights": dict(weights),
        "weighting": "One vote per answerable variant. Repeated originals receive one vote per variant.",
        "robustness": rate(
            [True] * passed + [False] * regressions, "Both pass / pairs with passing original."
        ),
        "regressions": rate(
            [True] * regressions + [False] * passed,
            "Only original passes / pairs with passing original.",
        ),
        "improvements": rate(
            [True] * improved + [False] * failed,
            "Only variant passes / pairs with failing original.",
        ),
        "original_failures": rate(
            [True] * (failed + improved) + [False] * (passed + regressions),
            "Failing original / assessed pairs.",
        ),
    }


def dialogues(details):
    groups = defaultdict(list)
    by_round = defaultdict(list)
    by_event = defaultdict(list)
    chats = {}
    for d in details:
        if "dialogue" in d:
            groups[d["dialogue"]].append(d)
        if d["follow_up"]:
            by_event["follow_up"].append(d["success"])
    for name, group in groups.items():
        first = None
        possible = []
        states = []
        for n, d in enumerate(group, 1):
            state = d["success"]
            states.append(state)
            by_round[n].append(state)
            for tag in d["events"]:
                by_event[tag].append(state)
            if first is not None:
                by_event["after_failure"].append(state)
                if state is False:
                    possible.append(n)
            elif state is False:
                first = n
        status = False if first else None if None in states else True
        chats[name] = {
            "success": status,
            "first_failure": first,
            "possible_follow_on": possible,
            "unassessed_rounds": [n for n, s in enumerate(states, 1) if s is None],
        }
        for d in group:
            d["failed_dialogue"] = status is False
    return {
        "definition": "Classified content successes / assessed turns, independent of evidence. A failed turn, including a technical error, fails the dialogue. Skipped follow-ups are later failures. Otherwise unresolved turns leave it open. Later failures indicate sequence only.",
        "by_round": {
            str(n): rate(states, "Successful turns / assessed turns in this round.")
            for n, states in by_round.items()
        },
        "errors": {
            key: rate(
                (None if s is None else not s for s in states),
                "Failed turns / assessed turns in this context.",
            )
            for key, states in by_event.items()
        },
        "complete": rate(
            (chat["success"] for chat in chats.values()),
            "All rounds successful / decided dialogues.",
        ),
        "chats": chats,
    }
