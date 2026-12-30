"""E11 — ¿el ranking transversal funciona entre CLASES DE ACTIVO?

E8 y E10 cerraron la puerta al ranking de acciones del S&P 500: IC ~0 y el
top-10 peor que tener todo a peso igual. La hipótesis que queda es que el
problema era el UNIVERSO, no el método. Aquí se prueba.

QUÉ DICE LA LITERATURA (para comparar en vez de celebrar):
  Asness, Moskowitz y Pedersen, momentum transversal largo-corto por clase:
    índices de países 0.73 | materias primas 0.53 | divisas 0.34
    RENTA FIJA 0.06 | todas combinadas 0.67
    correlación media entre el momentum de distintas clases: 0.21
  Goyal y Jegadeesh, 55 futuros 1985-2013: el transversal le gana al de series
  temporales SÓLO con escalado por volatilidad inversa (21.55% vs 14.75% a 12
  meses). Sin ese escalado, no.

PREDICCIONES REGISTRADAS ANTES DE CORRER:
  P1 El IC transversal será MAYOR que el 0.018 de acciones. Los Sharpe de AMP
     (0.5-0.7 por clase) implican más señal que la que medimos en el S&P 500.
  P2 El escalado por volatilidad inversa batirá al peso igual, porque a peso
     igual los activos de renta variable dominan la cartera y el "multiactivo"
     es en realidad una cartera de acciones.
  P3 La correlación del momentum entre clases será BAJA (~0.2 según AMP). Eso
     es amplitud real, lo único que la Ley Fundamental premia.
  P4 La renta fija será la clase más débil (AMP: 0.06).
  P5 Excluir los sectores de EE.UU. NO reducirá mucho la amplitud efectiva,
     porque están muy correlacionados con SPY y aportan amplitud contada, no
     real. Si al excluirlos la amplitud cae mucho, mi razonamiento está mal.

SUELO DE RESOLUCIÓN, declarado de antemano. Con ~50 activos la desviación del
IC bajo la nula es 1/raiz(N-1) = 0.14, frente a 0.046 con 466 acciones. Cada
medición es más ruidosa. El script calcula e imprime el IC mínimo detectable
con la muestra que haya; si el IC medido queda por debajo, la conclusión
honesta es "no se ve", no "no existe".

Uso:
    python -u scripts/run_e11_multiasset_rank.py            # descarga y mide
    python -u scripts/run_e11_multiasset_rank.py --sin-sectores
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aria.backtest.concentration_v1 import (  # noqa: E402
    ann, draw_paths, draw_summary, rebalance_dates, top_n_path, whole_universe,
)
from aria.data.multiasset_universe_v1 import (  # noqa: E402
    AMP_CROSS_CLASS_CORR, AMP_SHARPE, UNIVERSE, class_map, tickers,
)
from aria.validation.breadth_v1 import (  # noqa: E402
    effective_assets, expected_ir, ranking_persistence, required_ic,
)

DATA = ROOT / "data"
HORIZONS = (21, 63, 126)
NS = [5, 8, 12, 20]
SKIP_12_1 = 21   # AMP: 12 meses saltando el último
MIN_ASSETS = 12


def descargar(tks: list[str], refresh: bool = False) -> pd.DataFrame:
    f = DATA / "multiasset_panel.csv.gz"
    if f.exists() and not refresh:
        p = pd.read_csv(f, index_col=0, parse_dates=True)
        falta = [t for t in tks if t not in p.columns]
        if not falta:
            return p[[t for t in tks if t in p.columns]]
        print(f"faltan {len(falta)} tickers en la caché; se vuelve a bajar")
    import yfinance as yf

    DATA.mkdir(parents=True, exist_ok=True)
    print(f"descargando {len(tks)} ETFs de Yahoo...")
    df = yf.download(tks, period="max", auto_adjust=True, group_by="ticker",
                     threads=True, progress=False)
    cols = {}
    for t in tks:
        try:
            s = (df[t]["Close"] if len(tks) > 1 else df["Close"]).dropna()
        except KeyError:
            print(f"  {t}: sin datos")
            continue
        if len(s) > 250:
            cols[t] = s
    p = pd.DataFrame(cols).sort_index()
    p.index = pd.DatetimeIndex(p.index).tz_localize(None)
    p.to_csv(f, compression="gzip")
    return p


def puntajes(panel: pd.DataFrame, skip: int = SKIP_12_1) -> pd.DataFrame:
    from aria.features.cross_section_v1 import momentum_score

    try:
        out = momentum_score(panel, skip=skip)
        if isinstance(out, pd.DataFrame) and list(out.columns) == list(panel.columns):
            return out
    except Exception:
        pass
    return pd.DataFrame({c: momentum_score(panel[c].dropna(), skip=skip)
                         for c in panel.columns}).reindex(panel.index)


def ic_por_fecha(scores: pd.DataFrame, fwd: pd.DataFrame,
                 fechas: pd.DatetimeIndex, min_n: int = MIN_ASSETS) -> pd.Series:
    out = {}
    for d in fechas:
        j = pd.concat([scores.loc[d], fwd.loc[d]], axis=1).dropna()
        if len(j) >= min_n:
            out[d] = stats.spearmanr(j.iloc[:, 0], j.iloc[:, 1]).statistic
    return pd.Series(out, dtype=float).dropna()


def resumen_ic(ic: pd.Series, n_activos: float) -> dict:
    n = len(ic)
    if n < 6:
        return {"fechas": n}
    sd = ic.std(ddof=1)
    se = sd / np.sqrt(n)
    return {"fechas": n, "activos_medios": n_activos, "IC_medio": ic.mean(),
            "IC_sd": sd, "t": ic.mean() / se if se else np.nan,
            "IC_min_detectable": 2.8 * se,
            "se_ve": bool(abs(ic.mean()) > 2.8 * se)}


def tabla(filas, cols) -> str:
    df = pd.DataFrame(filas)
    return df[[c for c in cols if c in df.columns]].round(4).to_string(index=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-sectores", action="store_true",
                    help="excluye los sectores de EE.UU. (prueba P5)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--draws", type=int, default=200)
    ap.add_argument("--desde", default=None)
    a = ap.parse_args()

    tks = tickers(include_sectors=not a.sin_sectores)
    panel = descargar(tks, a.refresh)
    if a.desde:
        panel = panel[panel.index >= pd.Timestamp(a.desde)]

    print("\n" + "=" * 74)
    print("=== 1. Universo y cobertura ===")
    cm = class_map(list(panel.columns))
    filas = []
    for clase in UNIVERSE:
        ts = [t for t in panel.columns if cm.get(t) == clase]
        if not ts:
            continue
        inicios = {t: panel[t].dropna().index[0] for t in ts}
        filas.append({"clase": clase, "n": len(ts),
                      "desde_el_mas_viejo": min(inicios.values()).date(),
                      "desde_el_mas_nuevo": max(inicios.values()).date()})
    print(pd.DataFrame(filas).to_string(index=False))
    cuenta = panel.notna().sum(axis=1)
    arranque = cuenta[cuenta >= MIN_ASSETS].index[0]
    panel = panel[panel.index >= arranque]
    print(f"\n  {panel.shape[1]} ETFs | muestra utilizable desde "
          f"{arranque.date()} ({len(panel)} días, "
          f"{(panel.index[-1] - arranque).days / 365.25:.1f} años)")
    print(f"  activos disponibles por fecha: medio "
          f"{panel.notna().sum(axis=1).mean():.0f}, final {panel.iloc[-1].notna().sum()}")

    sc = puntajes(panel)
    fechas = rebalance_dates(panel.index, "M")

    print("\n" + "=" * 74)
    print("=== 2. IC transversal, con suelo de resolución ===")
    print("    (comparar contra el 0.018 que medimos en acciones del S&P 500)")
    filas = []
    for h in HORIZONS:
        fwd = panel.shift(-h) / panel - 1.0
        f = fechas[fechas <= panel.index[-1] - pd.Timedelta(days=int(h * 1.5))]
        ic = ic_por_fecha(sc, fwd, f)
        r = resumen_ic(ic, panel.notna().sum(axis=1).mean())
        filas.append({"horizonte_d": h, **r})
    print(tabla(filas, ["horizonte_d", "fechas", "activos_medios", "IC_medio",
                        "IC_sd", "t", "IC_min_detectable", "se_ve"]))
    mejor = max(filas, key=lambda x: x.get("IC_medio", -9))
    p1 = bool(mejor.get("IC_medio", 0) > 0.018)
    print(f"\n  mejor IC: {mejor.get('IC_medio', float('nan')):+.4f} a "
          f"{mejor['horizonte_d']}d | mínimo detectable "
          f"{mejor.get('IC_min_detectable', float('nan')):.4f}")
    print(f"  P1 {'SE CUMPLE' if p1 else 'FALLA'}: el IC "
          f"{'supera' if p1 else 'NO supera'} el 0.018 de las acciones")
    if not mejor.get("se_ve", False):
        print("  OJO: el IC medido no supera el suelo de resolución. La lectura")
        print("  honesta es 'no se ve con esta muestra', no 'no existe'.")

    print("\n" + "=" * 74)
    print("=== 3. Amplitud: ¿son apuestas independientes? ===")
    br = effective_assets(sc, fechas, on_changes=True)
    print(f"  activos en el universo        : {panel.shape[1]}")
    print(f"  apuestas INDEPENDIENTES (eig) : {br:.1f}")
    print(f"  redundancia                   : {panel.shape[1] / br:.1f}x"
          if br and np.isfinite(br) and br > 0 else "")
    # correlación del momentum entre clases: una serie por clase
    por_clase = {}
    for clase in UNIVERSE:
        ts = [t for t in panel.columns if cm.get(t) == clase]
        if len(ts) < 3:
            continue
        sub, subsc = panel[ts], sc[ts]
        f = fechas[fechas <= panel.index[-1] - pd.Timedelta(days=40)]
        serie = top_n_path(sub, subsc, max(2, len(ts) // 3), f,
                           weights="invvol")["returns"]
        if len(serie) > 24:
            por_clase[clase] = serie
    if len(por_clase) >= 3:
        cc = pd.DataFrame(por_clase).corr()
        print("\n  correlación entre el momentum de cada clase:")
        print(cc.round(2).to_string())
        off = cc.to_numpy()[np.triu_indices(len(cc), 1)]
        media = float(np.nanmean(off))
        print(f"\n  correlación media entre clases: {media:.2f}  "
              f"(AMP reporta {AMP_CROSS_CLASS_CORR})")
        p3 = bool(media < 0.40)
        print(f"  P3 {'SE CUMPLE' if p3 else 'FALLA'}: la amplitud "
              f"{'es real' if p3 else 'está inflada por correlación'}")
        print("\n  Sharpe del momentum por clase (contra AMP largo-corto):")
        for clase, serie in por_clase.items():
            m = ann(serie, 12)
            ref = AMP_SHARPE.get(clase)
            print(f"    {clase:15s} {m.get('sharpe', float('nan')):+.2f}"
                  + (f"   (AMP largo-corto {ref:+.2f})" if ref else ""))
        print("    OJO: el nuestro es LARGO-SOLO; el de AMP es largo-corto.")
        print("    No son comparables en nivel, sólo en orden relativo.")

    print("\n" + "=" * 74)
    print("=== 4. Carteras largo-solo: peso igual vs volatilidad inversa ===")
    for esquema in ("equal", "invvol"):
        ref = whole_universe(panel, fechas, weights=esquema,
                             min_assets=MIN_ASSETS)
        mref = ann(ref, 12)
        print(f"\n  --- pesos {esquema} ---")
        print(f"  referencia: TODO el universo  sharpe {mref.get('sharpe', float('nan')):+.3f}"
              f"  anual {mref.get('anual', float('nan')):+.2%}"
              f"  max_dd {mref.get('max_dd', float('nan')):+.1%}")
        filas = []
        for n in NS:
            if n > panel.shape[1]:
                continue
            res = top_n_path(panel, sc, n, fechas, bps=10.0,
                             max_turnover=1 / 3, weights=esquema)
            r = res["returns"]
            if len(r) < 24:
                continue
            m = ann(r, 12)
            j = pd.concat([r.rename("a"), ref.rename("b")], axis=1,
                          sort=True).dropna()
            exc = j["a"] - j["b"]
            filas.append({"N": n, **{k: m.get(k) for k in
                                     ("sharpe", "anual", "vol", "max_dd")},
                          "rotacion": res["turnover"].mean(),
                          "exc_anual": exc.mean() * 12,
                          "exc_t": exc.mean() / (exc.std(ddof=1) / np.sqrt(len(exc)))
                          if exc.std(ddof=1) else np.nan})
        if filas:
            print(tabla(filas, ["N", "sharpe", "anual", "vol", "max_dd",
                                "rotacion", "exc_anual", "exc_t"]))
            if esquema == "equal":
                eq_best = max(f["sharpe"] for f in filas)
            else:
                iv_best = max(f["sharpe"] for f in filas)
                mejor_exc = max(filas, key=lambda x: x.get("exc_t", -9))
    try:
        p2 = bool(iv_best > eq_best)
        print(f"\n  P2 {'SE CUMPLE' if p2 else 'FALLA'}: volatilidad inversa "
              f"{iv_best:+.3f} contra peso igual {eq_best:+.3f}")
    except NameError:
        print("\n  P2 no evaluable: faltan datos en uno de los esquemas")

    print("\n" + "=" * 74)
    print("=== 5. Dispersión entre selecciones (la lección de E10) ===")
    crudo = {}
    for n in NS:
        dr = draw_paths(panel, sc, n, fechas, pool_frac=0.40,
                        n_draws=a.draws, seed=11)
        if not dr.empty:
            crudo[n] = dr
        else:
            print(f"  N={n}: pool insuficiente, no medible")
    if crudo:
        comun = None
        for dr in crudo.values():
            comun = dr.index if comun is None else comun.intersection(dr.index)
        ref = whole_universe(panel, fechas, weights="invvol",
                            min_assets=MIN_ASSETS)
        filas = [{"N": n, **draw_summary(dr.loc[comun], 12, bench=ref)}
                 for n, dr in crudo.items()]
        print(tabla(filas, ["N", "periodos", "final_p05", "final_p50",
                            "final_p95", "final_ratio",
                            "prob_peor_que_universo"]))

    print("\n" + "=" * 74)
    print("=== 6. Ley Fundamental: ¿alcanza? ===")
    ic = mejor.get("IC_medio", float("nan"))
    rho, per_indep = ranking_persistence(sc, fechas)
    print(f"  autocorrelación del ranking entre meses : {rho:+.3f}")
    print(f"  periodos independientes por año          : {per_indep:.2f}"
          f"  (12 sin corregir)")
    print("  Un momentum de 12 meses cambia despacio: si el ranking de este mes")
    print("  es casi el del anterior, no son doce apuestas al año sino una")
    print("  repetida. Multiplicar por 12 infla la amplitud.")

    br_ingenua = br * 12.0
    br_corr = br * per_indep
    print(f"\n  amplitud INGENUA   : {br_ingenua:8.1f} apuestas/año "
          f"({br:.1f} activos x 12 meses)")
    print(f"  amplitud CORREGIDA : {br_corr:8.1f} apuestas/año "
          f"({br:.1f} activos x {per_indep:.2f})")

    filas = [{"TC": tc,
              "IR_ingenuo": expected_ir(ic, br_ingenua, tc),
              "IR_corregido": expected_ir(ic, br_corr, tc)}
             for tc in (0.3, 0.5, 0.8)]
    print()
    print(tabla(filas, ["TC", "IR_ingenuo", "IR_corregido"]))

    if np.isfinite(ic) and np.isfinite(br_corr) and br_corr > 0:
        req = required_ic(0.5, br_corr, 0.5)
        print(f"\n  IC necesario para IR=0.5 con TC=0.5 y amplitud corregida "
              f"{br_corr:.1f}: {req:.4f}")
        print(f"  IC medido: {ic:.4f} -> "
              + ("ALCANZA" if ic >= req else "NO alcanza"))
        suelo = mejor.get("IC_min_detectable", float("nan"))
        if np.isfinite(suelo) and req < suelo:
            print(f"  OJO: el IC requerido ({req:.4f}) está por debajo del suelo")
            print(f"  de resolución ({suelo:.4f}). Aunque alcance, no podemos")
            print("  demostrarlo con esta muestra.")

    # --- RECONCILIACIÓN: la ley contra lo que de verdad pasó ---------------
    print("\n  --- ¿se cree la ley a sí misma? ---")
    print("  Aquí se aplican DOS descuentos a la amplitud: correlación entre")
    print("  activos (autovalores) y persistencia temporal del ranking. Pueden")
    print("  solaparse y castigar dos veces lo mismo. La forma honesta de usar")
    print("  la ley no es creerle el número, es contrastarlo con lo observado.")
    try:
        obs = mejor_exc
        ir_obs = obs.get("exc_anual", float("nan"))
        print(f"\n  IR predicho (TC=0.5, amplitud corregida): "
              f"{expected_ir(ic, br_corr, 0.5):+.3f}")
        print(f"  exceso OBSERVADO de la mejor cartera invvol (N={obs['N']}): "
              f"{ir_obs:+.2%} anual, t={obs.get('exc_t', float('nan')):+.2f}")
        pred = expected_ir(ic, br_corr, 0.5)
        pred_ing = expected_ir(ic, br_ingenua, 0.5)
        print(f"  rango de la ley según el descuento: {pred:+.3f} a {pred_ing:+.3f}")
        print("\n  Si el exceso observado cae FUERA de ese rango por arriba, los")
        print("  descuentos son demasiado duros (o hay sobreajuste en la cartera).")
        print("  Si cae por debajo del extremo bajo, ni la versión más pesimista")
        print("  explica lo mal que fue, y el problema no es la amplitud.")
        print("  Referencia externa: AMP reportan IR 0.67 largo-corto con 65")
        print("  instrumentos; con TC=1 eso implica un IC cercano a 0.083, que")
        print("  está justo en el rango realista de 0.05 a 0.10.")
    except NameError:
        print("  (no hay cartera invvol para reconciliar)")


if __name__ == "__main__":
    main()
