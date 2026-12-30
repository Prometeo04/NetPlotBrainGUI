"""Point-in-time S&P 500 membership and data-coverage logic (pure, no I/O).

Source: fja05680/sp500 "S&P 500 Historical Components & Changes (Updated).csv"
Format: columns ``date,tickers``; one row per membership-change date, ``tickers``
is the comma-separated full member list effective from that date.

COVERAGE RULE: a (ticker, membership period) is covered by a price source only if
the source's history spans the period (first_date <= start + tol and
last_date >= end - tol). A reused ticker (new company, same symbol) therefore
counts as NOT covered, because its history starts too late.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import pandas as pd

MEMBERSHIP_URL = (
    "https://raw.githubusercontent.com/fja05680/sp500/master/"
    "S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv"
)


def parse_membership(text: str) -> dict[pd.Timestamp, frozenset[str]]:
    """Parse the CSV text into {effective_date: frozenset(tickers)}, sorted by date."""
    df = pd.read_csv(io.StringIO(text))
    if not {"date", "tickers"} <= set(df.columns):
        raise ValueError(f"unexpected columns: {list(df.columns)}")
    out: dict[pd.Timestamp, frozenset[str]] = {}
    for d, s in zip(pd.to_datetime(df["date"]), df["tickers"].astype(str)):
        out[d] = frozenset(t.strip() for t in s.split(",") if t.strip())
    return dict(sorted(out.items()))


def membership_periods(snapshots: dict[pd.Timestamp, frozenset[str]]) -> pd.DataFrame:
    """Collapse snapshots into continuous membership periods.

    Returns columns: ticker, start, end (NaT if still a member), is_open.
    A ticker that leaves and returns yields several rows.
    """
    dates = list(snapshots)
    open_start: dict[str, pd.Timestamp] = {}
    rows: list[tuple[str, pd.Timestamp, pd.Timestamp | pd.NaT]] = []
    prev: frozenset[str] = frozenset()
    for d in dates:
        cur = snapshots[d]
        for t in cur - prev:
            open_start[t] = d
        for t in prev - cur:
            rows.append((t, open_start.pop(t), d))
        prev = cur
    for t, s in open_start.items():
        rows.append((t, s, pd.NaT))
    df = pd.DataFrame(rows, columns=["ticker", "start", "end"])
    df["is_open"] = df["end"].isna()
    return df.sort_values(["start", "ticker"]).reset_index(drop=True)


def yahoo_symbol(ticker: str) -> str:
    """Class-share dots become dashes on Yahoo/Tiingo (BF.B -> BF-B)."""
    return ticker.replace(".", "-")


@dataclass(frozen=True)
class Span:
    first: pd.Timestamp
    last: pd.Timestamp


def covers(span: Span | None, start: pd.Timestamp, end, today: pd.Timestamp,
           tol_days: int = 60) -> bool:
    """True if the source history spans the whole membership period (± tol)."""
    if span is None:
        return False
    tol = pd.Timedelta(days=tol_days)
    end_eff = today if pd.isna(end) else end
    return bool(span.first <= start + tol and span.last >= end_eff - tol)


def add_coverage(periods: pd.DataFrame, spans: dict[str, Span | None],
                 column: str, today: pd.Timestamp, tol_days: int = 60) -> pd.DataFrame:
    """Add boolean ``column``: is each (ticker, period) covered by this source?"""
    out = periods.copy()
    out[column] = [
        covers(spans.get(r.ticker), r.start, r.end, today, tol_days)
        for r in out.itertuples()
    ]
    return out


def decade_of(ts: pd.Timestamp) -> str:
    return f"{(ts.year // 10) * 10}s"


def coverage_by_decade(table: pd.DataFrame, column: str, leavers_only: bool = False
                       ) -> pd.DataFrame:
    """Coverage % per decade of the period's END (when the stock left the index).

    Bias comes from leavers, so ``leavers_only=True`` excludes current members.
    Open periods are bucketed under 'actual'.
    """
    t = table if not leavers_only else table[~table["is_open"]]
    key = t["end"].map(lambda x: "actual" if pd.isna(x) else decade_of(x))
    g = t.groupby(key)[column].agg(["size", "sum"])
    g.columns = ["periodos", "cubiertos"]
    g["cobertura_%"] = (100 * g["cubiertos"] / g["periodos"]).round(1)
    return g


def membership_matrix(periods: pd.DataFrame, index: pd.DatetimeIndex,
                      today: pd.Timestamp | None = None) -> pd.DataFrame:
    """Boolean (date x ticker): was this ticker an index member on that date?

    Point-in-time by construction: a period contributes True only between its
    start and end, so a name that left in 2018 is False from 2018 onward.
    """
    today = today or pd.Timestamp.today().normalize()
    tickers = sorted(periods["ticker"].unique())
    m = pd.DataFrame(False, index=index, columns=tickers)
    for r in periods.itertuples():
        end = today if pd.isna(r.end) else r.end
        m.loc[(index >= r.start) & (index <= end), r.ticker] = True
    return m
