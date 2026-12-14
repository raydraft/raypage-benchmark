import sys

import pytest

from benchmark import __main__ as cli
from benchmark.pricing import estimate, reported_chat_cost


@pytest.mark.parametrize(("command", "live"), [("live", True), ("check", False)])
def test_run_mode_is_explicit(monkeypatch, command, live):
    calls = []
    reports = []
    monkeypatch.setattr(sys, "argv", ["benchmark", command, "runs/pilot"])
    monkeypatch.setattr(cli, "run", lambda directory, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(cli, "report", reports.append)
    cli.main()
    assert calls == [{"live": live}]
    assert len(reports) == int(live)


def test_local_estimate_and_reported_usage():
    pricing = estimate(
        {"turns": [{"question": "abc"}]}, {"documents": {"a": {"pages": ["abcd", "xyz"]}}}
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
