import sys

import pytest

from benchmark import __main__ as cli
from benchmark.pricing import estimate, reported_chat_cost


@pytest.mark.parametrize(("command", "live"), [("live", True), ("check", False)])
def test_run_mode_is_explicit(monkeypatch, command, live):
    calls = []
    reports = []
    monkeypatch.setattr(sys, "argv", ["benchmark", command, "runs/pilot"])
    monkeypatch.setattr(cli, "run", lambda directory, **kwargs: calls.append(kwargs) or ["out"])
    monkeypatch.setattr(cli, "report", reports.append)
    cli.main()
    assert [call.pop("live") for call in calls] == [live]
    assert calls[0]["image"] == cli.APP and calls[0]["repeats"] == 1
    assert (calls[0]["profile"] or {}).get("chat_model", "") in ("", "zai-org/GLM-5.3-Flash")
    assert len(reports) == int(live)


def test_local_estimate_and_reported_usage():
    rates = {"as_of": "2026-12-14", "input": "0.10", "output": "0.40", "embedding": "0.01"}
    pricing = estimate(
        {"turns": [{"question": "abc"}]}, {"documents": {"a": {"pages": ["abcd", "xyz"]}}}, rates
    )
    assert pricing["estimated_tokens"] == {"incoming": 8000, "outgoing": 400, "embeddings": 4}
    rows = [{"usage": None}, {"usage": {"input_tokens": None, "total_tokens": 500}}]
    assert reported_chat_cost(rows, pricing) is None
    rows.append({"usage": {"input_tokens": 1000, "output_tokens": 500}})
    historical = {"rates_eur_per_million": {"input": "1", "output": "2", "embedding": "0.1"}}
    assert reported_chat_cost(rows, historical) == {
        "uncached_eur_excl_vat": "0.002000",
        "turns_with_usage": 1,
    }
    assert reported_chat_cost(rows, None) is None
