import pandas as pd
import pytest

from aria.data.universe_v1 import (
    Span, add_coverage, coverage_by_decade, covers, membership_periods,
    parse_membership, yahoo_symbol,
)

CSV = (
    'date,tickers\n'
    '1996-01-02,"AAA,BBB,BF.B"\n'
    '1999-06-01,"AAA,BF.B,CCC"\n'
    '2005-03-01,"AAA,BBB,CCC"\n'
)


def _periods():
    return membership_periods(parse_membership(CSV))


def test_parse_membership_sorted_and_sets():
    m = parse_membership(CSV)
    assert list(m) == sorted(m)
    assert m[pd.Timestamp("1999-06-01")] == frozenset({"AAA", "BF.B", "CCC"})


def test_parse_rejects_bad_columns():
    with pytest.raises(ValueError):
        parse_membership("a,b\n1,2\n")


def test_periods_exit_return_and_open():
    p = _periods()
    b = p[p.ticker == "BBB"].sort_values("start")
    assert len(b) == 2  # left in 1999, came back in 2005
    assert b.iloc[0].end == pd.Timestamp("1999-06-01")
    assert b.iloc[1].is_open
    f = p[p.ticker == "BF.B"].iloc[0]
    assert f.end == pd.Timestamp("2005-03-01")
    assert p[p.ticker == "AAA"].iloc[0].is_open


def test_yahoo_symbol():
    assert yahoo_symbol("BF.B") == "BF-B"


TODAY = pd.Timestamp("2026-10-01")


def test_covers_requires_full_span():
    s, e = pd.Timestamp("1996-01-02"), pd.Timestamp("2005-03-01")
    assert covers(Span(pd.Timestamp("1990-01-01"), pd.Timestamp("2010-01-01")), s, e, TODAY)
    # reused ticker: history begins after membership started
    assert not covers(Span(pd.Timestamp("2012-01-01"), TODAY), s, e, TODAY)
    # history ends before the stock left (truncated)
    assert not covers(Span(pd.Timestamp("1990-01-01"), pd.Timestamp("2000-01-01")), s, e, TODAY)
    assert not covers(None, s, e, TODAY)


def test_covers_open_period_needs_recent_data():
    s = pd.Timestamp("2010-01-01")
    assert covers(Span(pd.Timestamp("2000-01-01"), TODAY), s, pd.NaT, TODAY)
    assert not covers(Span(pd.Timestamp("2000-01-01"), pd.Timestamp("2020-01-01")),
                      s, pd.NaT, TODAY)


def test_coverage_by_decade_leavers_only():
    p = _periods()
    spans = {"AAA": Span(pd.Timestamp("1990-01-01"), TODAY),
             "CCC": Span(pd.Timestamp("1990-01-01"), TODAY)}
    t = add_coverage(p, spans, "yahoo", TODAY)
    allc = coverage_by_decade(t, "yahoo")
    lv = coverage_by_decade(t, "yahoo", leavers_only=True)
    assert "actual" in allc.index and "actual" not in lv.index
    assert lv["cubiertos"].sum() == 0  # BBB (1st period) and BF.B have no data


def test_membership_matrix_is_point_in_time():
    from aria.data.universe_v1 import membership_matrix

    p = _periods()
    idx = pd.date_range("1996-01-01", "2026-01-01", freq="YE")
    m = membership_matrix(p, idx, today=pd.Timestamp("2026-10-01"))
    # BBB: miembro 1996-1999, fuera 1999-2005, dentro otra vez desde 2005
    assert m.loc[pd.Timestamp("1997-12-31"), "BBB"]
    assert not m.loc[pd.Timestamp("2001-12-31"), "BBB"]
    assert m.loc[pd.Timestamp("2010-12-31"), "BBB"]
    # BF.B salió en 2005 y no vuelve
    assert not m.loc[pd.Timestamp("2010-12-31"), "BF.B"]
    # el número de miembros nunca excede el universo
    assert m.sum(axis=1).max() <= p.ticker.nunique()
