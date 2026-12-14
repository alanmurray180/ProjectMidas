"""Tests for the gold rolling-average-return chart."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

import pytest

import midas.app as midas_app
from midas.clients import gold_returns as gr


def _rows(n: int = 900, start: date = date(2023, 1, 2)) -> list[dict]:
    rows, d, price = [], start, 180.0
    for i in range(n):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        price *= 1 + (0.004 if i % 3 else -0.005)
        rows.append({"date": d, "close": round(price, 2), "volume": 1})
        d += timedelta(days=1)
    return rows


def test_rolling_average_matches_a_direct_mean():
    closes = [100, 101, 99, 102, 104, 103]
    out = gr.rolling_average_return(closes, 3, annualise=1)
    assert out[:3] == [None, None, None]
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    for i in range(3, len(closes)):
        assert out[i] == pytest.approx(sum(rets[i - 3 : i]) / 3)


def test_rolling_average_is_annualised():
    closes = [100 * 1.001**i for i in range(30)]
    out = gr.rolling_average_return(closes, 21)
    assert out[-1] == pytest.approx(0.001 * 252)


def test_payload_ships_enough_history_for_the_longest_period():
    rows = _rows()
    payload = gr.returns_payload("GLD", rows, 365)
    first_shown = payload["dates"].index(payload["display_from"])
    assert first_shown == gr.MAX_PERIOD
    assert payload["latest_date"] == rows[-1]["date"].isoformat()
    assert len(payload["dates"]) == len(payload["closes"])
    assert date.fromisoformat(payload["display_from"]) >= rows[-1]["date"] - timedelta(days=365)


def test_short_history_keeps_everything_it_has():
    rows = _rows(100)
    payload = gr.returns_payload("GLD", rows, 30)
    assert payload["dates"][0] == rows[0]["date"].isoformat()


def test_falls_back_to_iau(monkeypatch):
    def fake(ticker, range_="1mo"):
        if ticker == "GLD":
            raise RuntimeError("GLD down")
        return _rows(50)

    monkeypatch.setattr(gr, "_fetch_yahoo_chart", fake)
    payload = midas_app._fetch_gold_returns(30)
    assert payload["ticker"] == "IAU"
    state, note = midas_app._panel_state("gold_returns", payload)
    assert state == "degraded" and "IAU" in note


def test_dead_feed_degrades_to_an_error_card(monkeypatch):
    def fake(ticker, range_="1mo"):
        raise RuntimeError("Yahoo down")

    monkeypatch.setattr(gr, "_fetch_yahoo_chart", fake)
    payload = midas_app._fetch_gold_returns(30)
    assert "error" in payload
    assert midas_app._panel_state("gold_returns", payload)[0] == "failed"


def test_card_renders_with_its_data(monkeypatch):
    monkeypatch.setattr(gr, "_fetch_yahoo_chart", lambda t, range_="1mo": _rows())
    payload = midas_app._fetch_gold_returns(365)
    assert midas_app._panel_state("gold_returns", payload) == ("ok", None)
    html = midas_app.render_context(
        {
            "gold_returns": payload,
            "other": midas_app.build_other({}),
            "period": "12m",
            "range_label": "12-month",
            "links": midas_app.STATIC_LINKS,
            "workflows": midas_app.WORKFLOW_LINKS,
            "generated_at": "2026-12-14 09:00 UTC",
            "generated_at_iso": "2026-12-14T09:00:00+00:00",
            "health": midas_app.panel_health({"gold_returns": payload}),
        }
    )
    assert "Rolling Average Return" in html
    assert html.count('data-slot="') == 3
    for p in gr.DEFAULT_PERIODS:
        assert f'value="{p}"' in html
    shipped = re.search(r'class="gr-data">(.*?)</script>', html, re.S).group(1)
    assert json.loads(shipped)["closes"] == payload["closes"]
