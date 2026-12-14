from dataclasses import replace

import pypdfium2 as pdfium

from benchmark.archive import documents
from benchmark.corpus import SEED, cases
from benchmark.household import (
    CLAIM,
    DEDUCTIBLE,
    LOSS,
    PAYOUT,
    REPAIR,
    balance,
    charges,
    household_documents,
)
from benchmark.render import render


def test_household_extends_the_search_space():
    records = household_documents()
    assert len(records) == 19 and records.keys().isdisjoint(documents())
    assert sum(doc.scan for doc in records.values()) == 12
    assert sum(len(doc.pages) for doc in records.values()) == 27
    assert cases("household") == cases("extended")
    for key, doc in records.items():
        _, pages, _ = render(replace(doc, scan=False), f"{SEED}/{key}")
        assert all(doc.subject in text and doc.date in text for text in pages)


def test_service_charge_correction_reconciles():
    assert balance(2023) == -8540
    assert balance(2024, original=True) == 38427
    assert balance(2024) == 21783
    assert balance(2024, original=True) - balance(2024) == REPAIR == 16644
    assert balance(2025) == 30932
    changes = [
        (a[0], a[2] - b[2])
        for a, b in zip(charges(2024, True), charges(2024), strict=True)
        if a != b
    ]
    assert changes == [("Hauswart", REPAIR)]
    docs = household_documents()
    assert "384,27 EUR" in docs["rentPaid"].pages[0]
    assert "166,44 EUR" in docs["rentRefund"].pages[0]


def test_settlement_scan_and_bank_credit():
    docs = household_documents()
    assert sum(row[2] for row in LOSS) == 94300
    assert PAYOUT == 94300 - 30000 - DEDUCTIBLE == 49300
    pdf, transcript, profile = render(docs["settlement"], f"{SEED}/settlement")
    assert profile != "digital"
    assert "04.12.26" in transcript[0] and "16.11.2026" in transcript[0]
    assert "493,00 €" in transcript[1] and CLAIM in transcript[1]
    bank = docs["insurancePaid"].pages[0]
    assert CLAIM in bank and "493,00 EUR" in bank
    with pdfium.PdfDocument(pdf) as parsed:
        assert len(parsed) == 2
        for page in parsed:
            assert not page.get_textpage().get_text_bounded()
