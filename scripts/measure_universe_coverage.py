"""Measure how much of the historical S&P 500 (1996+) free sources can price.

Decision this feeds: is a one-off paid source (Norgate) worth it?
    >= 85% combined coverage of LEAVERS -> not worth paying
    <= 50%                              -> worth paying
    in between                          -> judgement call (see report)

Usage (inside .venv, from the project root):
    python scripts/measure_universe_coverage.py                 # Yahoo only
    python scripts/measure_universe_coverage.py --tiingo-sample 40

Tiingo free tier: 50 requests/hour, 500 unique symbols/month. So Tiingo is
measured on a STRATIFIED SAMPLE of the Yahoo-missing periods (by decade of exit),
resumable via results/universe_tiingo_cache.json; one request every ~75 s.
The key is read from .env (TIINGO_API_KEY) and never printed.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aria.data.universe_v1 import (  # noqa: E402
    MEMBERSHIP_URL, Span, add_coverage, coverage_by_decade, decade_of,
    membership_periods, parse_membership, yahoo_symbol,
)

RES = ROOT / "results"
CACHE = ROOT / "data" / "cache"
TODAY = pd.Timestamp.today().normalize()


def load_membership() -> pd.DataFrame:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / "sp500_membership.csv"
    if not f.exists():
        print("descargando membresía histórica (fja05680/sp500)...")
        with urllib.request.urlopen(MEMBERSHIP_URL, timeout=60) as r:
            f.write_bytes(r.read())
    snaps = parse_membership(f.read_text(encoding="utf-8"))
    return membership_periods(snaps)


def _single(sym: str, attempts: int = 2) -> list[str] | None:
    """One ticker at a time: batch failures are often transient rate limits."""
    import yfinance as yf

    for i in range(attempts):
        try:
            h = yf.Ticker(sym).history(period="max", auto_adjust=True)["Close"].dropna()
            if len(h):
                return [str(h.index[0].date()), str(h.index[-1].date())]
            return None  # respuesta válida y vacía: delistado real, no insistir
        except Exception:
            if i + 1 < attempts:
                time.sleep(1.0)
    return None


def yahoo_spans(tickers: list[str], retry: bool = False,
                retry_only: set[str] | None = None, workers: int = 12
                ) -> dict[str, Span | None]:
    import yfinance as yf

    f = RES / "universe_yahoo_spans.json"
    cached: dict = json.loads(f.read_text()) if f.exists() else {}
    if retry:
        miss = [t for t, v in cached.items() if v is None
                and (retry_only is None or t in retry_only)]
        print(f"Reintento de {len(miss)} tickers sin datos, {workers} en paralelo...")
        rescued = 0
        with cf.ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_single, yahoo_symbol(t)): t for t in miss}
            for k, fut in enumerate(cf.as_completed(futs), 1):
                t = futs[fut]
                try:
                    v = fut.result()
                except Exception:
                    v = None
                if v:
                    cached[t] = v
                    rescued += 1
                if k % 50 == 0:
                    f.write_text(json.dumps(cached))
                    print(f"  {k}/{len(miss)} (rescatados {rescued})", flush=True)
        f.write_text(json.dumps(cached))
        print(f"  rescatados en total: {rescued} de {len(miss)}")
    todo = [t for t in tickers if t not in cached]
    if todo:
        print(f"Yahoo: {len(cached)} en caché, {len(todo)} por consultar")
    for i in range(0, len(todo), 80):
        chunk = todo[i:i + 80]
        syms = [yahoo_symbol(t) for t in chunk]
        try:
            df = yf.download(syms, period="max", auto_adjust=True, group_by="ticker",
                             threads=True, progress=False)
        except Exception as e:  # network hiccup: leave chunk uncached, retry next run
            print(f"  lote {i} falló ({e}); se reintenta en la próxima corrida")
            continue
        for t, s_ in zip(chunk, syms):
            try:
                close = (df[s_]["Close"] if len(syms) > 1 else df["Close"]).dropna()
            except KeyError:
                close = pd.Series(dtype=float)
            cached[t] = ([str(close.index[0].date()), str(close.index[-1].date())]
                         if len(close) else None)
        f.write_text(json.dumps(cached))
        print(f"  {min(i + 80, len(todo))}/{len(todo)}", flush=True)
    return {t: (Span(pd.Timestamp(v[0]), pd.Timestamp(v[1])) if v else None)
            for t, v in cached.items()}


def tiingo_span(ticker: str, key: str) -> Span | None | str:
    url = f"https://api.tiingo.com/tiingo/daily/{yahoo_symbol(ticker)}?token={key}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            m = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        return f"http {e.code}"
    if not m.get("startDate") or not m.get("endDate"):
        return None
    return Span(pd.Timestamp(m["startDate"]).tz_localize(None),
                pd.Timestamp(m["endDate"]).tz_localize(None))


def tiingo_sample(missing: pd.DataFrame, n: int, key: str) -> pd.DataFrame:
    """Stratified (by exit decade) sample of Yahoo-missing periods; resumable."""
    f = RES / "universe_tiingo_cache.json"
    cache: dict = json.loads(f.read_text()) if f.exists() else {}
    m = missing.copy()
    m["dec"] = m["end"].map(lambda x: "actual" if pd.isna(x) else decade_of(x))
    per = max(1, n // m["dec"].nunique())
    pick = (m.groupby("dec", group_keys=False)
              .apply(lambda g: g.sample(min(len(g), per), random_state=7)))
    for r in pick.itertuples():
        if r.ticker in cache:
            continue
        res = tiingo_span(r.ticker, key)
        if isinstance(res, str):
            print(f"  {r.ticker}: {res} (¿límite alcanzado? se detiene; reanuda luego)")
            break
        cache[r.ticker] = ([str(res.first.date()), str(res.last.date())] if res else None)
        f.write_text(json.dumps(cache))
        print(f"  Tiingo {r.ticker:7s} -> {cache[r.ticker]}")
        time.sleep(75)  # 50 req/hora
    spans = {t: (Span(pd.Timestamp(v[0]), pd.Timestamp(v[1])) if v else None)
             for t, v in cache.items()}
    pick = add_coverage(pick, spans, "tiingo", TODAY)
    return pick[pick["ticker"].isin(cache)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiingo-sample", type=int, default=0)
    ap.add_argument("--retry-missing", action="store_true",
                    help="reintenta en paralelo los que Yahoo no devolvió (fallos transitorios)")
    ap.add_argument("--retry-all", action="store_true",
                    help="reintenta también los que sólo son miembros actuales (más lento)")
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    RES.mkdir(exist_ok=True)

    p = load_membership()
    tickers = sorted(p["ticker"].unique())
    print(f"{len(tickers)} tickers históricos, {len(p)} periodos de membresía, "
          f"{int((~p.is_open).sum())} salidas")

    leavers_set = set(p.loc[~p.is_open, "ticker"])
    spans = yahoo_spans(tickers, a.retry_missing,
                        None if a.retry_all else leavers_set, a.workers)
    t = add_coverage(p, spans, "yahoo", TODAY)
    t.to_csv(RES / "universe_coverage_yahoo.csv", index=False)

    print("\n=== Cobertura Yahoo por década de SALIDA (sesgo = los que salieron) ===")
    print(coverage_by_decade(t, "yahoo").to_string())
    lv = t[~t.is_open]
    y_lv = 100 * lv["yahoo"].mean()
    print(f"\n  salidas cubiertas por Yahoo: {y_lv:.1f}%  ({int(lv.yahoo.sum())}/{len(lv)})")

    est = y_lv
    if a.tiingo_sample:
        from dotenv import load_dotenv

        load_dotenv()
        key = os.getenv("TIINGO_API_KEY")
        if not key:
            sys.exit("falta TIINGO_API_KEY en .env")
        miss = lv[~lv["yahoo"]]
        print(f"\n=== Tiingo: muestra estratificada de {len(miss)} salidas sin Yahoo ===")
        s = tiingo_sample(miss, a.tiingo_sample, key)
        if len(s):
            s["dec"] = s["end"].map(decade_of)
            rate = s.groupby("dec")["tiingo"].mean()
            miss = miss.assign(dec=miss["end"].map(decade_of))
            n_dec = miss.groupby("dec").size()
            extra = float((rate.reindex(n_dec.index).fillna(rate.mean()) * n_dec).sum())
            print(rate.round(2).to_string())
            est = 100 * (lv["yahoo"].sum() + extra) / len(lv)
            print(f"\n  Tiingo cubre ~{100 * s.tiingo.mean():.0f}% de lo que Yahoo no "
                  f"(n={len(s)}, intervalo ancho: muestra pequeña)")
    print(f"\n=== VEREDICTO (salidas, estimación combinada): {est:.1f}% ===")
    if est >= 85:
        print("  >=85%: no vale la pena pagar; usar fuentes gratuitas.")
    elif est <= 50:
        print("  <=50%: vale pagar un periodo corto (Norgate/Sharadar) y extraer todo.")
    else:
        print("  50-85%: zona gris. Medir el IC con lo disponible y compararlo contra\n"
              "  la lista actual; si la diferencia es pequeña, el sesgo no justifica pagar.")
    print("\nLimitación: Yahoo/Tiingo pueden devolver datos ajustados de otra empresa si el\n"
          "ticker se reutilizó; la regla de cobertura exige que el historial cubra todo el\n"
          "periodo, lo que descarta la mayoría de esos casos pero no todos.")


if __name__ == "__main__":
    main()
