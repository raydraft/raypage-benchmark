import json
import re
from collections import Counter
from hashlib import sha256

import pypdfium2 as pdfium
import pytest

from benchmark.archive import documents
from benchmark.corpus import FOLLOW_UPS, SEED, cases, generate
from benchmark.render import render
from benchmark.stack import configuration, run


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    root = tmp_path_factory.mktemp("archive") / "case"
    generate(root)
    return root


def test_pilot():
    docs = documents()
    turns = cases()
    assert len(docs) == 40 and sum(d.scan for d in docs.values()) == 16
    assert len({c.id for c in turns}) == len(turns) == 80
    assert Counter(c.kind for c in turns) == {
        "multi": 48,
        "single": 12,
        "partial": 8,
        "unknown": 8,
        "conflict": 4,
    }
    assert len(FOLLOW_UPS) == 8
    for i, c in enumerate(turns):
        if c.id in FOLLOW_UPS:
            assert i > 0 and turns[i - 1].id not in FOLLOW_UPS
        if c.kind == "multi":
            assert len({s.split(":")[0] for s in c.evidence}) > 1
        assert bool(c.expected) == bool(c.evidence) == (c.kind != "unknown")
        for location in c.evidence:
            key, _, page = location.partition(":")
            assert 1 <= int(page or 1) <= len(docs[key].pages)


def test_pdf_layers_and_hashes(bundle):
    spec = json.loads((bundle / "manifest.json").read_bytes())
    refs = json.loads((bundle / "references.json").read_bytes())
    assert len(list((bundle / "archive").iterdir())) == 40
    for item in spec["documents"]:
        content = (bundle / "archive" / (item["id"] + ".pdf")).read_bytes()
        assert sha256(content).hexdigest() == item["sha256"]
        source = refs["documents"][item["id"]]
        with pdfium.PdfDocument(content) as doc:
            assert len(doc) == item["pages"]
            for page in doc:
                text = page.get_textpage().get_text_bounded()
                assert bool(text.strip()) is not source["scan"]
                if text:
                    assert source["subject"] in text


def test_seeded_rendering():
    doc = documents()["paid"]
    assert render(doc, "a")[0] == render(doc, "a")[0] != render(doc, "b")[0]


def test_layouts_preserve_reference_fields(bundle):
    refs = json.loads((bundle / "references.json").read_bytes())["documents"]
    assert {d["profile"] for d in refs.values()} == {
        "digital",
        "color",
        "flatbed",
        "copy",
        "feeder",
    }
    fields = re.compile(
        r"[\d.]+,\d\d (?:EUR|Cent)|[\d.]+ kWh|\d\d\.\d\d\.\d{4}|"
        r"(?:L|S|W|K|F|E|BG|Z)-\d+|(?:Leon|Emma|Julia|Thomas) Bergmann"
    )
    for key, source in documents().items():
        opaque_id = sha256(f"{SEED}/{key}".encode()).hexdigest()[:16]
        rendered = refs[opaque_id]
        for body, transcript in zip(source.pages, rendered["pages"], strict=True):
            assert source.subject in transcript and source.date in transcript
            for value in fields.findall(body):
                assert value in transcript, (key, value)


def test_isolation(tmp_path):
    offline = configuration(tmp_path, False)
    assert all(network["internal"] for network in offline["networks"].values())
    assert "proxy" not in offline["services"]
    assert "AI_API_KEY_FILE" not in offline["services"]["raypage"]["environment"]
    live = configuration(tmp_path, True)
    assert [s for s, c in live["services"].items() if "outbound" in c["networks"]] == ["proxy"]
    for config in (offline, live):
        assert all("ports" not in s for s in config["services"].values())


def test_no_approval_no_provider(bundle, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "no")
    monkeypatch.setattr("getpass.getpass", lambda _: pytest.fail("Unexpected key request"))
    monkeypatch.setattr("benchmark.stack.execute", lambda *_: pytest.fail("Unexpected execution"))
    with pytest.raises(SystemExit, match="Cancelled"):
        run(bundle, estimate_eur="1.00")


def test_forecast_and_assessments_are_independent(bundle):
    refs = json.loads((bundle / "references.json").read_bytes())

    def source(key):
        return refs["documents"][sha256(f"{SEED}/{key}".encode()).hexdigest()[:16]]

    for year, estimate, refund in [
        (2023, "3.050,00 EUR", "3.120,00 EUR"),
        (2024, "3.842,17 EUR", "3.627,45 EUR"),
    ]:
        letter = source(f"forecast{year}")
        notice = source(f"tax{year}")
        assert letter["issuer"].startswith("Steuerbüro")
        assert notice["issuer"].startswith("Finanzamt")
        assert len(letter["pages"]) == 1
        assert estimate in letter["pages"][0] and refund not in letter["pages"][0]
        assert refund in notice["pages"][0]
        assert all(estimate not in page for page in notice["pages"])
    for key in ("tax2023", "tax2024", "amended"):
        notice = source(key)
        assert len(notice["pages"]) == 5
        for heading, page in zip(documents()[key].pages[1:], notice["pages"][1:], strict=True):
            assert " ".join(heading) in page
    assert "3.700,00 EUR" in source("amended")["pages"][0]
    assert "3.627,45" not in "".join(source("amended")["pages"])
    assert "3.842,17" not in "".join(source("amended")["pages"])
    assert "tax2025" not in documents()
