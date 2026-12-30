"""Carteras top-N a partir de un ranking, con rotación, costos y dispersión.

Reglas tomadas de cómo opera la industria (guideline público de Solactive US
Momentum, metodología MSCI) y de la literatura de diversificación:

  - Rebalanceo TRIMESTRAL por defecto. Solactive rebalancea el tercer viernes de
    marzo, junio, septiembre y diciembre; MSCI es semestral con disparadores
    mensuales. El mensual es la excepción, no la norma.
  - 180 constituyentes en Solactive, 50-100 es la recomendación práctica para
    una cartera de factor. Diez es muy por debajo de cualquier estándar.
  - Peso tope del 3% por nombre en Solactive, con el exceso redistribuido.
    Aquí se usa peso igual porque el panel no trae capitalización; el tope del
    3% es irrelevante con N <= 33 porque 1/N ya lo supera.
  - Límite de rotación: Solactive cambia como máximo 60 de 180 nombres por
    rebalanceo (33%). Se expone como `max_turnover`.

LA MEDICIÓN QUE IMPORTA. La literatura de diversificación dice que 20 acciones
al azar eliminan ~90% del riesgo diversificable EN PROMEDIO, pero que un
inversor que tiene UNA sola de esas carteras tiene baja probabilidad de obtener
ese beneficio (Raju y Agarwalla). Segobia va a tener una cartera, una vez. Por
eso aquí no basta el Sharpe del camino determinista: hace falta la DISPERSIÓN
entre selecciones plausibles.

Y son plausibles de verdad: con el IC que medimos en E8 (0.018), el nombre
ranqueado 5º y el 50º tienen retornos esperados casi indistinguibles. Sortear
N nombres del quintil superior no es una conveniencia de cálculo, es un modelo
honesto de lo poco que la señal realmente discrimina.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MONTHS = 12


def rebalance_dates(index: pd.DatetimeIndex, freq: str = "Q") -> pd.DatetimeIndex:
    """Último día hábil disponible de cada periodo. Q = trimestral (la norma)."""
    per = {"M": "M", "Q": "Q", "A": "Y"}[freq]
    s = pd.Series(index, index=index)
    return pd.DatetimeIndex(s.groupby(index.to_period(per)).last().values)


def inv_vol_weights(panel: pd.DataFrame, asof: pd.Timestamp, sel: list[str],
                    window: int = 63, floor: float = 1e-4) -> pd.Series:
    """Pesos proporcionales a 1/volatilidad, usando datos HASTA `asof`.

    Imprescindible en multiactivo: un ETF de bonos tiene ~5% de volatilidad y
    uno de renta variable ~18%. A peso igual, una cartera "multiactivo" es en
    realidad una cartera de acciones. Goyal y Jegadeesh encuentran que el
    transversal sólo le gana al de series temporales CON este escalado.
    """
    hist = panel.loc[panel.index <= asof, sel].tail(window + 1)
    vol = hist.pct_change().std()
    vol = vol.where(vol > floor)
    inv = 1.0 / vol
    if not np.isfinite(inv).any():
        return pd.Series(1.0 / len(sel), index=sel)
    inv = inv.fillna(inv.median())
    return inv / inv.sum()


def _valid(scores: pd.Series, fwd: pd.Series, mask: pd.Series | None) -> np.ndarray:
    ok = scores.notna().to_numpy(copy=True) & fwd.notna().to_numpy()
    if mask is not None:
        ok &= mask.to_numpy(dtype=bool)
    return ok


def top_n_path(panel: pd.DataFrame, scores: pd.DataFrame, n: int,
               dates: pd.DatetimeIndex, mask: pd.DataFrame | None = None,
               bps: float = 0.0, max_turnover: float | None = None,
               weights: str = "equal", vol_window: int = 63
               ) -> dict:
    """Camino determinista: mantener los N mejores, rebalanceando en `dates`.

    Devuelve retornos por periodo, rotación y el número efectivo de nombres.
    `bps` se cobra por lado sobre la fracción renovada.
    `weights`: "equal" (dentro de un universo homogéneo) o "invvol"
    (obligatorio cuando el universo mezcla clases de activo).
    """
    if weights not in ("equal", "invvol"):
        raise ValueError(f"weights debe ser 'equal' o 'invvol', no {weights!r}")
    rets, turns, held = {}, {}, []
    prev: set[str] = set()
    for a, b in zip(dates[:-1], dates[1:]):
        fwd = panel.loc[b] / panel.loc[a] - 1.0
        ok = _valid(scores.loc[a], fwd, None if mask is None else mask.loc[a])
        if ok.sum() < n:
            continue
        cand = scores.loc[a].where(ok).dropna().sort_values(ascending=False)
        sel = set(cand.index[:n])
        if max_turnover is not None and prev:
            # respetar el límite: conservar los que siguen mejor ranqueados
            max_cambios = int(np.floor(max_turnover * n))
            entran = [t for t in cand.index[:n] if t not in prev][:max_cambios]
            quedan = [t for t in cand.index if t in prev][:n - len(entran)]
            sel = set(quedan + entran)
            if len(sel) < n:  # completar con los mejores disponibles
                for t in cand.index:
                    if len(sel) >= n:
                        break
                    sel.add(t)
        rot = len(sel - prev) / n if prev else 1.0
        lista = sorted(sel)
        if weights == "invvol":
            w = inv_vol_weights(panel, a, lista, vol_window)
            bruto = float((w * fwd[lista]).sum())
        else:
            bruto = float(fwd[lista].mean())
        r = bruto - rot * 2.0 * bps / 10000.0
        rets[b], turns[b], prev = r, rot, sel
        held.append(len(sel))
    return {"returns": pd.Series(rets, dtype=float),
            "turnover": pd.Series(turns, dtype=float),
            "n_medio": float(np.mean(held)) if held else np.nan}


MIN_POOL_RATIO = 1.5  # el sorteo necesita margen real de elección


def draw_paths(panel: pd.DataFrame, scores: pd.DataFrame, n: int,
               dates: pd.DatetimeIndex, mask: pd.DataFrame | None = None,
               pool_frac: float = 0.20, n_draws: int = 200, seed: int = 11,
               bps: float = 0.0) -> pd.DataFrame:
    """Dispersión entre selecciones plausibles.

    En cada rebalanceo sortea N nombres del `pool_frac` superior del ranking.
    Devuelve (periodos x n_draws) de retornos: cada columna es una cartera que
    un inversor podría haber tenido siguiendo la misma señal.

    Si el pool no tiene al menos `MIN_POOL_RATIO * n` nombres, devuelve un
    DataFrame VACÍO en vez de uno degenerado. Sortear 100 de un pool de 66
    devuelve siempre el mismo conjunto y reporta dispersión cero, que no es
    "no hay dispersión" sino "no se puede medir con este universo".
    """
    rng = np.random.default_rng(seed)
    filas, idx = [], []
    for a, b in zip(dates[:-1], dates[1:]):
        fwd = panel.loc[b] / panel.loc[a] - 1.0
        ok = _valid(scores.loc[a], fwd, None if mask is None else mask.loc[a])
        cand = scores.loc[a].where(ok).dropna().sort_values(ascending=False)
        pool = int(round(pool_frac * len(cand)))
        if pool < MIN_POOL_RATIO * n:
            continue
        vals = fwd[cand.index[:pool]].to_numpy(dtype=float)
        pick = np.array([rng.choice(pool, size=n, replace=False)
                         for _ in range(n_draws)])
        filas.append(vals[pick].mean(axis=1) - 2.0 * bps / 10000.0)
        idx.append(b)
    return pd.DataFrame(filas, index=pd.DatetimeIndex(idx))


def ann(r: pd.Series, per_year: float) -> dict:
    r = r.dropna()
    if len(r) < 4 or r.std(ddof=1) == 0:
        return {"periodos": len(r)}
    mu, sd = r.mean() * per_year, r.std(ddof=1) * np.sqrt(per_year)
    eq = (1 + r).cumprod()
    return {"periodos": len(r), "anual": mu, "vol": sd, "sharpe": mu / sd,
            "peor": r.min(), "max_dd": float((eq / eq.cummax() - 1).min()),
            "final": float(eq.iloc[-1])}


def draw_summary(draws: pd.DataFrame, per_year: float,
                 bench: pd.Series | None = None) -> dict:
    """Percentiles del Sharpe y de la riqueza final entre selecciones.

    OJO con el Sharpe: es INVARIANTE A ESCALA, así que su dispersión apenas
    depende de N. Concentrar sube la volatilidad de la cartera pero sube en la
    misma proporción el ruido de su media, y el cociente se compensa; la
    dispersión del Sharpe estimado va como 1/raiz(T), con T = número de
    periodos. La magnitud que SÍ depende de N, y que es la que vive el
    inversor, es la RIQUEZA FINAL y la probabilidad de quedar por debajo de la
    referencia. Por eso `final_ratio` (p95/p05) es la columna que manda.
    """
    if draws.empty:
        return {}
    sh, fin = [], []
    bench_final = (float((1 + bench.reindex(draws.index).dropna()).prod())
                   if bench is not None else None)
    for c in draws.columns:
        m = ann(draws[c], per_year)
        if "sharpe" in m:
            sh.append(m["sharpe"])
            fin.append(m["final"])
    sh, fin = np.array(sh), np.array(fin)
    q = lambda x, p: float(np.percentile(x, p)) if len(x) else np.nan
    lo, hi = q(fin, 5), q(fin, 95)
    out = {"periodos": len(draws),
           "sharpe_p05": q(sh, 5), "sharpe_p50": q(sh, 50), "sharpe_p95": q(sh, 95),
           "sharpe_sd": float(sh.std(ddof=1)) if len(sh) > 1 else np.nan,
           "final_p05": lo, "final_p50": q(fin, 50), "final_p95": hi,
           "final_ratio": (hi / lo) if lo and lo > 0 else np.nan,
           "final_cv": float(fin.std(ddof=1) / fin.mean()) if len(fin) > 1 else np.nan}
    if bench_final is not None and len(fin):
        # la pregunta del inversor: ¿acabé con menos plata que teniendo todo?
        out["prob_peor_que_universo"] = float((fin < bench_final).mean())
        out["bench_final"] = bench_final
    return out


def whole_universe(panel: pd.DataFrame, dates: pd.DatetimeIndex,
                   mask: pd.DataFrame | None = None, weights: str = "equal",
                   vol_window: int = 63, min_assets: int = 10) -> pd.Series:
    """Referencia honesta: tener TODO el universo, al mismo esquema de pesos."""
    out = {}
    for a, b in zip(dates[:-1], dates[1:]):
        fwd = panel.loc[b] / panel.loc[a] - 1.0
        ok = fwd.notna().to_numpy(copy=True)
        if mask is not None:
            ok &= mask.loc[a].to_numpy(dtype=bool)
        if ok.sum() < min_assets:
            continue
        sel = list(panel.columns[ok])
        if weights == "invvol":
            w = inv_vol_weights(panel, a, sel, vol_window)
            out[b] = float((w * fwd[sel]).sum())
        else:
            out[b] = float(fwd[sel].mean())
    return pd.Series(out, dtype=float)


def equal_weight_universe(panel: pd.DataFrame, dates: pd.DatetimeIndex,
                          mask: pd.DataFrame | None = None) -> pd.Series:
    """Compatibilidad con E10: el universo a peso igual."""
    return whole_universe(panel, dates, mask, weights="equal")
