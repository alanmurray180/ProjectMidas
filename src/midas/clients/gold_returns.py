"""Daily gold closes for the rolling-average-return chart.

The chart plots the mean daily return over a trailing window of N trading
days, annualised, for up to three windows the reader chooses in the page.
The page is static, so the periods cannot go back to a server: the build
ships the daily closes and the page does the averaging.
:func:`rolling_average_return` is the reference for that sum, and the
tests hold the payload to it.

The series is GLD rather than the GC=F futures the ratio card uses.  A
continuous futures series jumps at every roll by the carry between
contracts, roughly 0.7% every two months for gold, and a daily-return
average picks up each jump as a real return.  GLD tracks spot with no
roll; its 0.40% a year fee shows up as a constant drag of about that much
on the annualised figure.  IAU is the fallback.
"""

from __future__ import annotations

from datetime import date, timedelta

from midas.clients.etf import _fetch_yahoo_chart

# Tried in order; the first to answer is the series.
GOLD_RETURN_TICKERS = ("GLD", "IAU")

# Five years of daily closes: enough for the longest window the page
# accepts on top of the 12-month view's display span.
GOLD_RETURNS_RANGE = "5y"

# Trading days a year, for annualising, and the longest window accepted
# (two years) so the shipped history stays bounded.
TRADING_DAYS = 252
MAX_PERIOD = 504

# One month, one quarter, one year of trading days.
DEFAULT_PERIODS = (21, 63, 252)


def fetch_gold_closes(range_: str = GOLD_RETURNS_RANGE) -> tuple[str, list[dict]]:
    """Return ``(ticker, closes)`` from the first ticker that answers."""
    last_exc: Exception | None = None
    for ticker in GOLD_RETURN_TICKERS:
        try:
            rows = _fetch_yahoo_chart(ticker, range_=range_)
        except Exception as exc:
            last_exc = exc
            continue
        if rows:
            return ticker, rows
    raise RuntimeError(f"No gold ETF history available: {last_exc}")


def rolling_average_return(
    closes: list[float], period: int, annualise: int = TRADING_DAYS
) -> list[float | None]:
    """Mean daily simple return over the trailing *period* days, annualised.

    One value per close, aligned with *closes*; ``None`` until *period*
    daily returns exist.  Returned as a fraction (0.12 = 12% a year).
    """
    if period < 1:
        raise ValueError("period must be at least one trading day")
    returns = [None] + [
        (closes[i] / closes[i - 1] - 1) if closes[i - 1] else 0.0
        for i in range(1, len(closes))
    ]
    out: list[float | None] = [None] * len(closes)
    running = 0.0
    for i in range(1, len(closes)):
        running += returns[i]
        if i > period:
            running -= returns[i - period]
        if i >= period:
            out[i] = running / period * annualise
    return out


def returns_payload(
    ticker: str, rows: list[dict], display_days: int, today: date | None = None
) -> dict:
    """Trim the closes to what the page needs and package them for it.

    The page plots from ``display_from``; it needs ``MAX_PERIOD`` closes
    before that so the longest window it accepts has a value on day one.
    """
    rows = [r for r in rows if r.get("close")]
    if len(rows) < 2:
        raise ValueError("Too few gold closes to compute a return")
    latest = rows[-1]["date"]
    display_from = (today or latest) - timedelta(days=display_days)
    first_shown = next(
        (i for i, r in enumerate(rows) if r["date"] >= display_from), len(rows) - 1
    )
    keep_from = max(0, first_shown - MAX_PERIOD)
    kept = rows[keep_from:]
    return {
        "ticker": ticker,
        "dates": [r["date"].isoformat() for r in kept],
        "closes": [r["close"] for r in kept],
        "display_from": kept[first_shown - keep_from]["date"].isoformat(),
        "latest_date": latest.isoformat(),
        "default_periods": list(DEFAULT_PERIODS),
        "max_period": MAX_PERIOD,
        "trading_days": TRADING_DAYS,
    }
