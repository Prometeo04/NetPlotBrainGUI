"""Panel de precios punto-en-el-tiempo para una ventana reciente.

Idea: Tiingo tiene delistados recientes completos; Yahoo no tiene ninguno.
Gastando la cuota gratuita de Tiingo SÓLO en los que salieron del índice dentro
de la ventana, el universo deja de tener huecos y el sesgo de supervivencia
se vuelve medible de verdad (no una cota inferior).

Tres fases:
    python -u scripts/build_pit_panel.py                  # 1. dimensiona el trabajo
    python -u scripts/build_pit_panel.py --fetch          # 2. baja lo que falta (lento)
    python -u scripts/build_pit_panel.py --build          # 3. escribe el panel

Límites del plan libre de Tiingo: 50 peticiones/hora, 500 símbolos únicos/mes.
La fase 2 es reanudable: córtala con Ctrl+C y vuelve a lanzarla cuando quieras.
"""
from __future__ import annotations

import argparse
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
    MEMBERSHIP_URL, Span, membership_periods, parse_membership, yahoo_symbol,
)

RES = ROOT / "results"
CACHE = ROOT / "data" / "cache"
TII = ROOT / "data" / "prices" / "tiingo"
TODAY = pd.Timestamp.today().normalize()


def membership() -> pd.DataFrame:
    f = CACHE / "sp500_membership.csv"
    if not f.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(MEMBERSHIP_URL, timeout=60) as r:
            f.write_bytes(r.read())
    return membership_periods(parse_membership(f.read_text(encoding="utf-8")))


def yahoo_cache() -> dict[str, Span | None]:
    f = RES / "universe_yahoo_spans.json"
    if not f.exists():
        sys.exit("falta results/universe_yahoo_spans.json "
                 "(corre antes measure_universe_coverage.py)")
    return {t: (Span(pd.Timestamp(v[0]), pd.Timestamp(v[1])) if v else None)
            for t, v in json.loads(f.read_text()).items()}


def in_window(p: pd.DataFrame, start: pd.Timestamp) -> pd.DataFrame:
    """Periodos de membresía que se solapan con [start, hoy]."""
    end = p["end"].fillna(TODAY)
    w = p[end >= start].copy()
    w["win_start"] = w["start"].clip(lower=start)
    w["win_end"] = end[end >= start]
    return w


def classify(w: pd.DataFrame, spans: dict[str, Span | None], tol_days: int = 10
             ) -> pd.DataFrame:
    """Para cada ticker de la ventana: ¿Yahoo cubre su tramo en la ventana?"""
    tol = pd.Timedelta(days=tol_days)
    rows = []
    for t, g in w.groupby("ticker"):
        a, b = g["win_start"].min(), g["win_end"].max()
        s = spans.get(t)
        ok = bool(s and s.first <= a + tol and s.last >= b - tol)
        rows.append((t, a, b, bool(g["is_open"].any()), ok))
    return pd.DataFrame(rows, columns=["ticker", "desde", "hasta", "vigente", "yahoo"])


STOP_CODES = {429, 403, 401}  # cuota o credencial: detenerse
# 404 = el símbolo no existe en Tiingo: anotarlo y seguir


def tiingo_get(sym: str, key: str, start: str):
    url = (f"https://api.tiingo.com/tiingo/daily/{sym}/prices"
           f"?startDate={start}&endDate={TODAY.date()}&token={key}")
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in STOP_CODES:
            return f"STOP http {e.code}"
        return f"skip http {e.code}"
    except Exception as e:
        return f"skip {type(e).__name__}"


def verdict(n: int, first, last, desde, hasta, tol_days: int = 45) -> str:
    """Clasifica lo descargado. La distinción crítica es truncado vs reúso.

    ok        el rango cubre todo el tramo de membresía
    truncado  el FINAL coincide (la acción murió cuando debía) pero falta
              historia al principio -> sirve: el nombre entra más tarde
    reuso     el rango no corresponde a esta empresa. Otro emisor heredó el
              símbolo (SE fue Spectra Energy, hoy es Sea Limited; ALTR fue
              Altera, hoy es Altair) -> hay que descartarlo: pegar sus precios
              sería mezclar dos empresas distintas bajo un mismo nombre
    vacio     sin datos; casi siempre un cambio de nombre
    """
    if n == 0:
        return "vacio"
    tol = pd.Timedelta(days=tol_days)
    fin_correcto = abs((last - hasta).days) <= tol_days
    if not fin_correcto or first > hasta:
        return "reuso"
    return "ok" if first <= desde + tol else "truncado"


def fetch(need: pd.DataFrame, key: str, pause: float = 73.0) -> None:
    TII.mkdir(parents=True, exist_ok=True)
    pend = [r for r in need.itertuples() if not (TII / f"{r.ticker}.csv").exists()]
    print(f"faltan {len(pend)} símbolos; ~{len(pend) * pause / 3600:.1f} h "
          f"a {int(3600 / pause)} peticiones/hora. Ctrl+C y reanuda cuando quieras.")
    tally = {"ok": 0, "truncado": 0, "reuso": 0, "vacio": 0, "saltado": 0}
    for i, r in enumerate(pend, 1):
        d = tiingo_get(yahoo_symbol(r.ticker), key, str(pd.Timestamp(r.desde).date()))
        if isinstance(d, str) and d.startswith("STOP"):
            print(f"  {r.ticker}: {d} -> cuota o credencial. Reanuda más tarde.")
            break
        if isinstance(d, str):  # 404 y demás: anotar vacío y seguir
            (TII / f"{r.ticker}.csv").write_text("date,adjClose\n")
            tally["saltado"] += 1
            print(f"  [{i}/{len(pend)}] {r.ticker:7s} {d}", flush=True)
        elif d:
            df = pd.DataFrame(d)[["date", "adjClose"]]
            df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
            df.to_csv(TII / f"{r.ticker}.csv", index=False)
            v = verdict(len(df), df["date"].min(), df["date"].max(),
                        pd.Timestamp(r.desde), pd.Timestamp(r.hasta))
            tally[v] = tally.get(v, 0) + 1
            flag = ""
            if v != "ok":
                flag = (f"  <- {v.upper()} (esperaba "
                        f"{pd.Timestamp(r.desde).date()}..{pd.Timestamp(r.hasta).date()}, "
                        f"llegó {df['date'].min().date()}..{df['date'].max().date()})")
            print(f"  [{i}/{len(pend)}] {r.ticker:7s} {len(df):5d} filas{flag}", flush=True)
        else:
            (TII / f"{r.ticker}.csv").write_text("date,adjClose\n")
            tally["vacio"] += 1
            print(f"  [{i}/{len(pend)}] {r.ticker:7s}     0 filas  <- VACÍO "
                  f"(¿cambio de ticker?)", flush=True)
        if i < len(pend):
            time.sleep(pause)
    print(f"\n  ok: {tally['ok']}  truncados: {tally['truncado']} (sirven)  "
          f"reúso: {tally['reuso']} (se descartan)  "
          f"vacíos: {tally['vacio']}  saltados: {tally['saltado']}")


def build(cl: pd.DataFrame, start: pd.Timestamp) -> None:
    import yfinance as yf

    cols: dict[str, pd.Series] = {}
    yh = cl[cl["yahoo"]]["ticker"].tolist()
    print(f"Yahoo: {len(yh)} símbolos en lotes de 80...")
    for i in range(0, len(yh), 80):
        chunk = yh[i:i + 80]
        syms = [yahoo_symbol(t) for t in chunk]
        df = yf.download(syms, start=str(start.date()), auto_adjust=True,
                         group_by="ticker", threads=True, progress=False)
        for t, s in zip(chunk, syms):
            try:
                c = (df[s]["Close"] if len(syms) > 1 else df["Close"]).dropna()
            except KeyError:
                continue
            if len(c):
                cols[t] = c
        print(f"  {min(i + 80, len(yh))}/{len(yh)}", flush=True)
    want = cl.set_index("ticker")
    cen: dict[str, int] = {}
    for f in sorted(TII.glob("*.csv")):
        d = pd.read_csv(f)
        if f.stem not in want.index:
            continue
        w = want.loc[f.stem]
        if not len(d):
            cen["vacio"] = cen.get("vacio", 0) + 1
            continue
        dt = pd.to_datetime(d["date"])
        v = verdict(len(d), dt.min(), dt.max(),
                    pd.Timestamp(w["desde"]), pd.Timestamp(w["hasta"]))
        cen[v] = cen.get(v, 0) + 1
        if v in ("ok", "truncado"):
            cols.setdefault(f.stem, pd.Series(d["adjClose"].values, index=dt))
    print(f"Tiingo, censo de los {sum(cen.values())} archivos bajados: "
          + "  ".join(f"{k}={v}" for k, v in sorted(cen.items())))
    print(f"  añadidos al panel: {cen.get('ok', 0) + cen.get('truncado', 0)}")
    panel = pd.DataFrame(cols).sort_index()
    panel = panel[panel.index >= start]
    panel.index = panel.index.tz_localize(None) if panel.index.tz else panel.index
    out = ROOT / "data" / "pit_panel.csv.gz"
    panel.to_csv(out, compression="gzip")
    print(f"\npanel: {panel.shape[0]} días x {panel.shape[1]} activos -> {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--pause", type=float, default=73.0)
    a = ap.parse_args()
    start = pd.Timestamp(a.start)

    w = in_window(membership(), start)
    cl = classify(w, yahoo_cache())
    salidas = cl[~cl["vigente"]]
    need = salidas[~salidas["yahoo"]].sort_values("hasta", ascending=False)

    print(f"=== Universo que tocó el S&P 500 desde {start.date()} ===")
    print(f"  tickers distintos        : {len(cl)}")
    print(f"  vigentes hoy             : {int(cl.vigente.sum())}")
    print(f"  salieron en la ventana   : {len(salidas)}")
    print(f"  de esas, Yahoo cubre     : {int(salidas.yahoo.sum())} "
          f"({100 * salidas.yahoo.mean():.0f}%)")
    print(f"  a pedir a Tiingo         : {len(need)}")
    if len(need) > 500:
        print("  OJO: supera los 500 símbolos/mes del plan libre.")
    print(f"  cobertura total si Tiingo responde: "
          f"{100 * (cl.yahoo.sum() + len(need)) / len(cl):.0f}% "
          f"(hoy {100 * cl.yahoo.mean():.0f}%)")
    print(f"\n  salidas por año: ")
    print(salidas.groupby(salidas["hasta"].dt.year)["yahoo"]
          .agg(salidas="size", con_yahoo="sum").to_string())
    need.to_csv(RES / "pit_need_tiingo.csv", index=False)

    print("\n  Nota: en la descarga, un ticker VACÍO suele ser un cambio de nombre")
    print("  (AmerisourceBergen->Cencora, PerkinElmer->Revvity): la empresa sigue viva")
    print("  bajo otro símbolo, su historial no se perdió y NO genera sesgo de")
    print("  supervivencia. Un ticker con historial completo sí es una salida real.")

    if a.fetch:
        from dotenv import load_dotenv

        load_dotenv()
        key = os.getenv("TIINGO_API_KEY")
        if not key:
            sys.exit("falta TIINGO_API_KEY en .env")
        print("\n=== Descarga Tiingo ===")
        fetch(need, key, a.pause)
    if a.build:
        print("\n=== Construcción del panel ===")
        build(cl, start)


if __name__ == "__main__":
    main()
