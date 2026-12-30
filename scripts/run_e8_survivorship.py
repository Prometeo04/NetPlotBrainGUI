"""E8 — ¿cuánto vale el sesgo de supervivencia en el IC transversal?

Diseño: el MISMO panel de precios, las MISMAS fechas, el MISMO factor.
Lo único que cambia es quién entra en la sección transversal.

  universo PIT        : los que eran miembros del índice ESE día
  universo supervivientes : los que son miembros HOY (lo que hace un backtest ingenuo)

La diferencia de IC entre ambos ES el sesgo, medido y no supuesto.

Predicciones registradas ANTES de correrlo (si fallan, se reporta igual).
Ojo: para un factor de tendencia las dos direcciones NO coinciden, y por eso
se miden las dos cosas por separado:
  P1 el IC será MENOR en supervivientes. Las empresas que mueren bajan antes de
     morir: el factor las manda al fondo del ranking y aciertan. Quitarlas borra
     los aciertos más limpios del factor, así que el IC baja, no sube.
  P2 el retorno del decil superior será MAYOR en supervivientes. Ése es el sesgo
     clásico: la cartera que sí comprarías se ve mejor de lo que fue.
  P3 ambas brechas crecerán con el horizonte (más tiempo, más salidas dentro).
P1 y P2 juntas dicen algo útil: el sesgo castiga la MEDICIÓN del factor y
favorece la SIMULACIÓN de la cartera. No es el mismo error en el mismo sentido.

Uso:  python -u scripts/run_e8_survivorship.py
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aria.data.universe_v1 import (  # noqa: E402
    MEMBERSHIP_URL, membership_matrix, membership_periods, parse_membership,
)
from aria.features.cross_section_v1 import momentum_score, trend_score  # noqa: E402

HORIZONS = (21, 63, 126)
MIN_NAMES = 30


def load_panel(path: Path) -> pd.DataFrame:
    if not path.exists():
        sys.exit(f"falta {path}: corre antes build_pit_panel.py --build")
    p = pd.read_csv(path, index_col=0, parse_dates=True)
    idx = pd.DatetimeIndex(p.index)
    p.index = idx.tz_localize(None) if idx.tz is not None else idx
    return p.sort_index()


def load_periods() -> pd.DataFrame:
    f = ROOT / "data" / "cache" / "sp500_membership.csv"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(MEMBERSHIP_URL, timeout=60) as r:
            f.write_bytes(r.read())
    return membership_periods(parse_membership(f.read_text(encoding="utf-8")))


def as_panel(fn, prices: pd.DataFrame) -> pd.DataFrame:
    """El factor puede aceptar el panel entero o una serie por activo; admite ambos."""
    try:
        out = fn(prices)
        if isinstance(out, pd.DataFrame) and list(out.columns) == list(prices.columns):
            return out
    except Exception:
        pass
    return pd.DataFrame({c: fn(prices[c].dropna()) for c in prices.columns}).reindex(
        prices.index)


def forward_returns(prices: pd.DataFrame, h: int) -> pd.DataFrame:
    return prices.shift(-h) / prices - 1.0


def ic_series(factor: pd.DataFrame, fwd: pd.DataFrame, mask: pd.DataFrame,
              dates: pd.DatetimeIndex) -> pd.Series:
    """Spearman transversal por fecha, dentro del universo que marca `mask`."""
    out = {}
    for d in dates:
        f = factor.loc[d].where(mask.loc[d])
        r = fwd.loc[d].where(mask.loc[d])
        both = pd.concat([f, r], axis=1).dropna()
        if len(both) >= MIN_NAMES:
            out[d] = stats.spearmanr(both.iloc[:, 0], both.iloc[:, 1]).statistic
    return pd.Series(out, dtype=float).dropna()


def top_decile_return(factor: pd.DataFrame, fwd: pd.DataFrame, mask: pd.DataFrame,
                      dates: pd.DatetimeIndex, q: float = 0.9) -> pd.Series:
    out = {}
    for d in dates:
        f = factor.loc[d].where(mask.loc[d])
        r = fwd.loc[d].where(mask.loc[d])
        both = pd.concat([f, r], axis=1).dropna()
        if len(both) >= MIN_NAMES:
            thr = both.iloc[:, 0].quantile(q)
            sel = both[both.iloc[:, 0] >= thr]
            if len(sel):
                out[d] = sel.iloc[:, 1].mean()
    return pd.Series(out, dtype=float).dropna()


def summarise(ic: pd.Series, label: str) -> dict:
    n = len(ic)
    t = ic.mean() / (ic.std(ddof=1) / np.sqrt(n)) if n > 1 and ic.std(ddof=1) > 0 else np.nan
    return {"universo": label, "n_fechas": n, "IC_medio": ic.mean(),
            "IC_sd": ic.std(ddof=1), "IR": ic.mean() / ic.std(ddof=1) if ic.std(ddof=1) else np.nan,
            "t": t}


def paired_test(a: pd.Series, b: pd.Series) -> tuple[float, float, int]:
    """Las dos series comparten fechas: la prueba debe ser pareada."""
    j = pd.concat([a.rename("a"), b.rename("b")], axis=1).dropna()
    d = j["a"] - j["b"]
    if len(d) < 3 or d.std(ddof=1) == 0:
        return np.nan, np.nan, len(d)
    t, p = stats.ttest_rel(j["a"], j["b"])
    return float(d.mean()), float(p), len(d)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default=str(ROOT / "data" / "pit_panel.csv.gz"))
    ap.add_argument("--freq", default="ME")
    a = ap.parse_args()

    prices = load_panel(Path(a.panel))
    per = load_periods()
    today = pd.Timestamp.today().normalize()

    mask_pit = membership_matrix(per, prices.index, today).reindex(
        columns=prices.columns, fill_value=False)
    vivos = set(per.loc[per.is_open, "ticker"])
    mask_surv = mask_pit.copy()
    mask_surv.loc[:, [c for c in mask_surv.columns if c not in vivos]] = False

    # fechas de rebalanceo = último día hábil disponible de cada periodo
    dates = prices.groupby(prices.index.to_period("M")).tail(1).index

    print(f"panel: {prices.shape[0]} días x {prices.shape[1]} activos "
          f"({prices.index[0].date()} a {prices.index[-1].date()})")
    print(f"miembros medios por fecha  PIT: {mask_pit.loc[dates].sum(axis=1).mean():.0f}"
          f"  supervivientes: {mask_surv.loc[dates].sum(axis=1).mean():.0f}")
    print(f"nombres que desaparecen del universo superviviente: "
          f"{mask_pit.any().sum() - mask_surv.any().sum()}")

    for fname, fn in (("trend_score", trend_score), ("momentum_score", momentum_score)):
        factor = as_panel(fn, prices)
        print(f"\n{'=' * 62}\n=== factor: {fname} ===")
        for h in HORIZONS:
            fwd = forward_returns(prices, h)
            d = dates[dates <= prices.index[-1] - pd.Timedelta(days=int(h * 1.5))]
            ic_p = ic_series(factor, fwd, mask_pit, d)
            ic_s = ic_series(factor, fwd, mask_surv, d)
            rows = [summarise(ic_p, "PIT"), summarise(ic_s, "supervivientes")]
            diff, p, n = paired_test(ic_s, ic_p)
            td_p = top_decile_return(factor, fwd, mask_pit, d)
            td_s = top_decile_return(factor, fwd, mask_surv, d)
            td_diff, td_p_val, _ = paired_test(td_s, td_p)
            print(f"\n--- horizonte {h} días ---")
            print(pd.DataFrame(rows).round(4).to_string(index=False))
            print(f"  sesgo en IC        : {diff:+.4f}  (p={p:.3f}, n={n} fechas)")
            print(f"  sesgo en decil sup.: {td_diff:+.4%}  (p={td_p_val:.3f}) por periodo")

    print("\n=== LECTURA ===")
    print("  Un sesgo positivo significa que el universo de supervivientes INFLA")
    print("  el resultado. Compara su tamaño contra el IC propio: un sesgo de")
    print("  +0.01 sobre un IC de 0.03 es un tercio del hallazgo; sobre 0.08, ruido.")
    print("  Si el sesgo del decil superior es mucho menor que el del IC global,")
    print("  P2 se confirma y una cartera larga top-N sufre menos de lo que temíamos.")


if __name__ == "__main__":
    main()
