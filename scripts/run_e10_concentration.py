"""E10 — ¿cuánto cuesta tener diez nombres en vez de cien?

E9b midió el techo de la idea: el decil superior de momentum le ganó al mercado
+6.7% anual sobre un siglo, y +4.5% desde 2015 (sin significancia). Pero ese
decil son CIENTOS de nombres ponderados por capitalización. El producto quiere
DIEZ. Este experimento mide la distancia entre las dos cosas.

REGLAS TOMADAS DE LA INDUSTRIA, no inventadas:
  - Rebalanceo TRIMESTRAL por defecto (Solactive US Momentum: tercer viernes de
    marzo, junio, septiembre, diciembre; MSCI: semestral con disparadores).
  - Momentum 12-2, la definición de Fama-French y la que validamos en E9a.
  - Tope de rotación del 33% por rebalanceo (Solactive: 60 de 180 nombres).
  - Referencia: el universo a PESO IGUAL, no cero. Es la alternativa real.

PREDICCIONES REGISTRADAS ANTES DE CORRER:
  P1 El Sharpe del camino determinista SUBIRÁ al concentrar. AlphaArchitect lo
     reporta sobre las 1,500 mayores de EE.UU. 1992-2025: el 5% superior rindió
     más que el 50% superior.
  P2 Pero la DISPERSIÓN DE RIQUEZA FINAL entre selecciones plausibles crecerá
     al concentrar, y la probabilidad de quedar por debajo del universo subirá.
     Raju y Agarwalla: 20 acciones al azar eliminan ~90% del riesgo
     diversificable en promedio, pero un inversor con UNA de esas carteras
     tiene baja probabilidad de obtener ese beneficio.
     (No se usa la dispersión del SHARPE: es invariante a escala y apenas
     depende de N; ver aria/backtest/concentration_v1.py)
  P3 El N donde la mejora mediana deja de compensar el riesgo de cola estará
     POR ENCIMA de 10, en la zona de 30 a 50. La literatura recomienda 50-100
     para una cartera de factor (Elton y Gruber, AlphaArchitect).
  P4 Con N=10 la rotación será lo bastante alta para que los costos importen.

Uso:  python -u scripts/run_e10_concentration.py
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aria.backtest.concentration_v1 import (  # noqa: E402
    ann, draw_paths, draw_summary, equal_weight_universe, rebalance_dates,
    top_n_path,
)
from aria.data.universe_v1 import (  # noqa: E402
    MEMBERSHIP_URL, membership_matrix, membership_periods, parse_membership,
)

CACHE = ROOT / "data" / "cache"
NS = [10, 20, 30, 50, 100, 180]
SKIP_12_2 = 42
BPS = [0.0, 10.0, 20.0, 40.0]


def cargar_panel(path: Path) -> pd.DataFrame:
    if not path.exists():
        sys.exit(f"falta {path}: corre antes build_pit_panel.py --build")
    p = pd.read_csv(path, index_col=0, parse_dates=True)
    i = pd.DatetimeIndex(p.index)
    p.index = i.tz_localize(None) if i.tz is not None else i
    return p.sort_index()


def cargar_mascara(panel: pd.DataFrame) -> pd.DataFrame:
    f = CACHE / "sp500_membership.csv"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(MEMBERSHIP_URL, timeout=60) as r:
            f.write_bytes(r.read())
    per = membership_periods(parse_membership(f.read_text(encoding="utf-8")))
    return membership_matrix(per, panel.index, pd.Timestamp.today().normalize()
                             ).reindex(columns=panel.columns, fill_value=False)


def puntajes(panel: pd.DataFrame) -> pd.DataFrame:
    from aria.features.cross_section_v1 import momentum_score

    try:
        out = momentum_score(panel, skip=SKIP_12_2)
        if isinstance(out, pd.DataFrame) and list(out.columns) == list(panel.columns):
            return out
    except Exception:
        pass
    return pd.DataFrame({c: momentum_score(panel[c].dropna(), skip=SKIP_12_2)
                         for c in panel.columns}).reindex(panel.index)


def tabla(filas: list[dict], cols: list[str]) -> str:
    df = pd.DataFrame(filas)
    cols = [c for c in cols if c in df.columns]
    return df[cols].round(3).to_string(index=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default=str(ROOT / "data" / "pit_panel.csv.gz"))
    ap.add_argument("--draws", type=int, default=200)
    ap.add_argument("--freq", default="Q", choices=["Q", "M"])
    ap.add_argument("--pool-frac", type=float, default=0.20,
                    help="fracción superior del ranking de la que se sortea. "
                         "0.20 = quintil. Subírlo a 0.33 permite medir N mayores, "
                         "a cambio de un pool menos selectivo")
    a = ap.parse_args()

    panel = cargar_panel(Path(a.panel))
    mask = cargar_mascara(panel)
    sc = puntajes(panel)
    per_year = {"Q": 4, "M": 12}[a.freq]
    dates = rebalance_dates(panel.index, a.freq)
    print(f"panel: {panel.shape[0]} días x {panel.shape[1]} activos "
          f"({panel.index[0].date()} a {panel.index[-1].date()})")
    print(f"rebalanceo {a.freq}: {len(dates)} fechas | miembros medios "
          f"{mask.loc[dates].sum(axis=1).mean():.0f}")

    uni = equal_weight_universe(panel, dates, mask)
    mu = ann(uni, per_year)
    print(f"\nREFERENCIA universo a peso igual: sharpe {mu['sharpe']:+.3f}  "
          f"anual {mu['anual']:+.2%}  max_dd {mu['max_dd']:+.1%}")

    print("\n" + "=" * 74)
    print("=== 1. Camino determinista: los N mejores, con tope de rotación 33% ===")
    filas, caminos = [], {}
    for n in NS:
        if n > panel.shape[1]:
            continue
        res = top_n_path(panel, sc, n, dates, mask, bps=0.0, max_turnover=1 / 3)
        r = res["returns"]
        if r.empty:
            continue
        caminos[n] = r
        m = ann(r, per_year)
        j = pd.concat([r.rename("a"), uni.rename("b")], axis=1, sort=True).dropna()
        exc = (j["a"] - j["b"])
        me = ann(exc, per_year)
        filas.append({"N": n, **{k: m.get(k) for k in
                                 ("sharpe", "anual", "vol", "max_dd", "final")},
                      "rotacion": res["turnover"].mean(),
                      "exc_anual": me.get("anual"), "exc_sharpe": me.get("sharpe"),
                      "exc_t": (exc.mean() / (exc.std(ddof=1) / np.sqrt(len(exc))))
                      if len(exc) > 3 and exc.std(ddof=1) > 0 else np.nan})
    print(tabla(filas, ["N", "sharpe", "anual", "vol", "max_dd", "final",
                        "rotacion", "exc_anual", "exc_sharpe", "exc_t"]))
    det = pd.DataFrame(filas).set_index("N")
    p1 = bool(det["sharpe"].idxmax() <= 30)
    print(f"\n  mejor Sharpe en N={det['sharpe'].idxmax()}")
    print(f"  P1 {'SE CUMPLE' if p1 else 'FALLA'}: concentrar "
          f"{'sube' if p1 else 'NO sube'} el Sharpe del camino único")

    print("\n" + "=" * 74)
    print("=== 2. LA MEDICIÓN QUE IMPORTA: dispersión entre selecciones ===")
    print(f"    (sorteando N nombres del {a.pool_frac:.0%} superior; con IC 0.018 el")
    print("     5º y el 50º del ranking son casi indistinguibles, así que es realista)")
    # Primero recolectar, luego RECORTAR A FECHAS COMUNES. Sin esto, una N que
    # descarta trimestres (porque el pool no alcanza) cubre menos periodos y su
    # riqueza final no es comparable con las demás: parece peor sin serlo.
    crudo: dict[int, pd.DataFrame] = {}
    for n in NS:
        if n > panel.shape[1]:
            continue
        dr = draw_paths(panel, sc, n, dates, mask, pool_frac=a.pool_frac,
                        n_draws=a.draws, seed=11)
        if dr.empty:
            sug = ("  Prueba --pool-frac 0.33" if a.pool_frac < 0.33
                   else "  (universo insuficiente para este N)")
            print(f"  N={n}: el pool superior ({a.pool_frac:.0%}) no tiene 1.5xN "
                  f"nombres; dispersión NO MEDIBLE.{sug}")
            continue
        crudo[n] = dr
    if not crudo:
        sys.exit("ninguna N medible; sube --pool-frac")
    comun = None
    for dr in crudo.values():
        comun = dr.index if comun is None else comun.intersection(dr.index)
    descartes = {n: len(dr) - len(comun) for n, dr in crudo.items()}
    if any(v > 0 for v in descartes.values()):
        print(f"  recortado a {len(comun)} fechas comunes para que la riqueza "
              f"final sea comparable (periodos perdidos por N: "
              f"{ {k: v for k, v in descartes.items() if v} })")
    filas2 = []
    for n, dr in crudo.items():
        s = draw_summary(dr.loc[comun], per_year, bench=uni)
        if s:
            filas2.append({"N": n, **s})
    print(tabla(filas2, ["N", "periodos", "final_p05", "final_p50", "final_p95",
                         "final_ratio", "final_cv", "bench_final",
                         "prob_peor_que_universo", "sharpe_p50", "sharpe_sd"]))
    dis = pd.DataFrame(filas2).set_index("N")
    medibles = sorted(dis.index)
    # P2 se juzga por la DISPERSIÓN (que es lo predicho), y la probabilidad de
    # quedar por debajo se reporta aparte: son dos cosas distintas.
    rat = dis["final_ratio"].dropna()
    p2 = bool(len(rat) >= 3 and rat.is_monotonic_decreasing)
    print(f"\n  P2 {'SE CUMPLE' if p2 else 'FALLA'}: la dispersión de riqueza "
          f"{'cae monotónicamente al diversificar' if p2 else 'NO es monótona en N'}")
    if len(medibles) >= 2:
        lo, hi = medibles[0], medibles[-1]
        print(f"  riqueza final p95/p05: N={lo} -> {dis.loc[lo,'final_ratio']:.2f}x, "
              f"N={hi} -> {dis.loc[hi,'final_ratio']:.2f}x")
        print(f"  prob. de quedar bajo el universo: N={lo} -> "
              f"{dis.loc[lo,'prob_peor_que_universo']:.1%}, N={hi} -> "
              f"{dis.loc[hi,'prob_peor_que_universo']:.1%}")
        print("  (la dispersión del Sharpe se reporta pero NO mide esto: es")
        print("   invariante a escala y apenas depende de N)")

    print("\n" + "=" * 74)
    print("=== 3. Rotación y costos ===")
    filas3 = []
    for n in (10, 30, 100):
        if n > panel.shape[1]:
            continue
        fila = {"N": n}
        for b in BPS:
            res = top_n_path(panel, sc, n, dates, mask, bps=b, max_turnover=1 / 3)
            m = ann(res["returns"], per_year)
            fila[f"sharpe_{int(b)}bps"] = m.get("sharpe")
            fila["rotacion"] = res["turnover"].mean()
        filas3.append(fila)
    print(tabla(filas3, ["N", "rotacion"] + [f"sharpe_{int(b)}bps" for b in BPS]))

    print("\n=== LECTURA ===")
    if len(medibles) >= 2 and 10 in dis.index:
        d10 = dis.loc[10]
        print(f"  Con N=10, la riqueza final del percentil 5 es {d10['final_p05']:.2f}x "
              f"y la del 95 es {d10['final_p95']:.2f}x: un rango de "
              f"{d10['final_ratio']:.2f} a 1.")
        print(f"  Y {d10['prob_peor_que_universo']:.0%} de las selecciones acaban por")
        print("  debajo de simplemente tener el universo entero a peso igual.")
        print("  Eso es lo que asumes al concentrar: no el resultado medio, sino el")
        print("  rango de resultados que te puede tocar con una sola cartera.")


if __name__ == "__main__":
    main()
