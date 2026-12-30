"""E9a — ¿el momentum está muerto, o nuestro código está mal?

E8 dio IC ~0 en el S&P 500 2015-2026. Ese cero admite dos lecturas y hasta
ahora no podíamos separarlas:
    (a) el momentum transversal no paga en esta ventana
    (b) nuestro cálculo tiene un error
Este experimento las separa usando la serie que la literatura publica
(Kenneth French, gratis, mensual desde 1927).

PREDICCIONES REGISTRADAS ANTES DE CORRER (se reportan aunque fallen):
  P1 El premio del momentum (UMD) en 2015-2026 será cercano a cero o negativo,
     frente a claramente positivo antes de 2009. Es la afirmación que hice en
     el mensaje anterior; aquí deja de ser mi palabra y pasa a ser un número.
  P2 Nuestro spread de deciles correlacionará > 0.50 con el UMD publicado en
     los meses comunes. Los universos no son iguales (nosotros S&P 500 grande,
     French todo EE.UU.), así que no esperamos 1.0; pero si sale ~0 hay un bug.
  P3 Si P1 y P2 se cumplen, el cero de E8 es una medición correcta de un factor
     apagado, no un error. Si P1 falla y P2 falla, el error es nuestro.

Uso:  python -u scripts/run_e9a_replication.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aria.data.famafrench_v1 import (  # noqa: E402
    block_titles, download, inspect, parse_monthly,
)

CACHE = ROOT / "data" / "cache"
# French define el momentum 12_2: formación de t-12 a t-2. Nuestro
# momentum_score por defecto salta 21 días (1 mes); para replicar hay que
# saltar ~42 (2 meses). Si no, comparamos definiciones distintas.
SKIP_12_2 = 42


def fetch(name: str, refresh: bool = False) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"ff_{name}.csv"
    if refresh or not f.exists():
        print(f"descargando {name} de la French Data Library...")
        f.write_text(download(name), encoding="utf-8")
    return f.read_text(encoding="utf-8")


def read(name: str, block: int = 0, refresh: bool = False) -> pd.DataFrame:
    """Lee un dataset y, si el formato no encaja, IMPRIME EL DIAGNÓSTICO.

    Sin esto, un formato inesperado cuesta una ronda entera de ida y vuelta.
    """
    txt = fetch(name, refresh)
    try:
        return parse_monthly(txt, block=block)
    except (ValueError, IndexError) as e:
        print(f"\n!!! no se pudo leer {name}: {e}")
        print(f"!!! archivo en: {CACHE / f'ff_{name}.csv'}")
        print("--- cómo es el archivo realmente ---")
        print(inspect(txt))
        print("--- fin del diagnóstico ---")
        sys.exit(1)


def ann(r: pd.Series) -> tuple[float, float, float]:
    """media anualizada, volatilidad anualizada, Sharpe (12 meses)."""
    r = r.dropna()
    if len(r) < 12 or r.std(ddof=1) == 0:
        return np.nan, np.nan, np.nan
    m, s = r.mean() * 12, r.std(ddof=1) * np.sqrt(12)
    return m, s, m / s


def tstat(r: pd.Series) -> float:
    r = r.dropna()
    if len(r) < 3 or r.std(ddof=1) == 0:
        return np.nan
    return r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))


def our_decile_spread(panel: pd.DataFrame, mask: pd.DataFrame, q: float = 0.1
                      ) -> pd.Series:
    """Spread decil alto menos decil bajo, mensual, con nuestro propio código."""
    from aria.features.cross_section_v1 import momentum_score

    try:
        f = momentum_score(panel, skip=SKIP_12_2)
        if not (isinstance(f, pd.DataFrame) and list(f.columns) == list(panel.columns)):
            raise TypeError
    except Exception:
        f = pd.DataFrame({c: momentum_score(panel[c].dropna(), skip=SKIP_12_2)
                          for c in panel.columns}).reindex(panel.index)
    me = panel.groupby(panel.index.to_period("M")).tail(1).index
    out = {}
    for a, b in zip(me[:-1], me[1:]):
        sc = f.loc[a].where(mask.loc[a]) if mask is not None else f.loc[a]
        fwd = (panel.loc[b] / panel.loc[a] - 1.0)
        both = pd.concat([sc, fwd], axis=1).dropna()
        if len(both) < 50:
            continue
        lo = both[both.iloc[:, 0] <= both.iloc[:, 0].quantile(q)]
        hi = both[both.iloc[:, 0] >= both.iloc[:, 0].quantile(1 - q)]
        if len(lo) and len(hi):
            out[b.to_period("M").to_timestamp("M")] = (hi.iloc[:, 1].mean()
                                                       - lo.iloc[:, 1].mean())
    return pd.Series(out, dtype=float)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default=str(ROOT / "data" / "pit_panel.csv.gz"))
    ap.add_argument("--refresh", action="store_true",
                    help="vuelve a descargar aunque haya caché")
    ap.add_argument("--inspect", action="store_true",
                    help="solo muestra cómo son los archivos de French y sale")
    a = ap.parse_args()

    if a.inspect:
        for n in ("momentum_factor", "momentum_deciles"):
            print(f"\n===== {n} =====")
            print(inspect(fetch(n, a.refresh)))
            print("títulos de bloque:", block_titles(fetch(n)))
        return

    # ---------- 1. El premio del momentum publicado, década por década ----------
    umd = read("momentum_factor", refresh=a.refresh).iloc[:, 0].dropna()
    print(f"UMD publicado: {len(umd)} meses, {umd.index[0]:%Y-%m} a {umd.index[-1]:%Y-%m}")

    print("\n=== 1. Premio del momentum por década (datos de French) ===")
    rows = []
    for d0 in range(1930, 2030, 10):
        r = umd[(umd.index.year >= d0) & (umd.index.year < d0 + 10)]
        if len(r) < 24:
            continue
        m, s, sh = ann(r)
        rows.append({"década": f"{d0}s", "meses": len(r), "anual": m,
                     "vol": s, "sharpe": sh, "t": tstat(r)})
    print(pd.DataFrame(rows).round(3).to_string(index=False))

    print("\n=== 2. Subperiodos: ¿se apagó después de 2009? ===")
    tramos = {"completo 1927-hoy": (1927, 2100), "antes de 2009": (1927, 2009),
              "2009-hoy": (2009, 2100), "nuestra ventana 2015-hoy": (2015, 2100)}
    rows = []
    for k, (y0, y1) in tramos.items():
        r = umd[(umd.index.year >= y0) & (umd.index.year < y1)]
        m, s, sh = ann(r)
        rows.append({"tramo": k, "meses": len(r), "anual": m, "vol": s,
                     "sharpe": sh, "t": tstat(r)})
    tab = pd.DataFrame(rows)
    print(tab.round(3).to_string(index=False))
    pre = tab.loc[tab.tramo == "antes de 2009", "sharpe"].iloc[0]
    post = tab.loc[tab.tramo == "nuestra ventana 2015-hoy", "sharpe"].iloc[0]
    p1 = bool(post < 0.25 and pre > post)
    print(f"\n  P1 {'SE CUMPLE' if p1 else 'FALLA'}: Sharpe antes de 2009 = {pre:.2f}, "
          f"en nuestra ventana = {post:.2f}")

    # ---------- 3. Deciles publicados en nuestra ventana ----------
    dec = read("momentum_deciles", block=0, refresh=a.refresh).dropna(how="all")
    titulos = block_titles(fetch("momentum_deciles"))
    print(f"\n=== 3. Deciles publicados (bloque: {titulos[0][:48]!r}) ===")
    spread_ff = (dec.iloc[:, -1] - dec.iloc[:, 0]).dropna()
    for k, (y0, y1) in tramos.items():
        r = spread_ff[(spread_ff.index.year >= y0) & (spread_ff.index.year < y1)]
        m, s, sh = ann(r)
        print(f"  {k:26s} D10-D1 anual {m:+.2%}  sharpe {sh:+.2f}  ({len(r)} meses)")

    # ---------- 4. LA VALIDACIÓN: ¿nuestro código mide lo mismo? ----------
    print("\n=== 4. Validación del pipeline: nuestro spread vs el publicado ===")
    pf = Path(a.panel)
    if not pf.exists():
        print(f"  falta {pf}: corre build_pit_panel.py --build")
        return
    panel = pd.read_csv(pf, index_col=0, parse_dates=True)
    idx = pd.DatetimeIndex(panel.index)
    panel.index = idx.tz_localize(None) if idx.tz is not None else idx
    panel = panel.sort_index()

    from aria.data.universe_v1 import membership_matrix, membership_periods, parse_membership

    per = membership_periods(parse_membership(
        (CACHE / "sp500_membership.csv").read_text(encoding="utf-8")))
    mask = membership_matrix(per, panel.index, pd.Timestamp.today().normalize()
                             ).reindex(columns=panel.columns, fill_value=False)
    ours = our_decile_spread(panel, mask)
    j = pd.concat([ours.rename("nuestro"), spread_ff.rename("french")],
                  axis=1, sort=True).dropna()
    print(f"  meses comunes: {len(j)}")
    if len(j) < 24:
        print("  muy pocos meses comunes para concluir")
        return
    c = j["nuestro"].corr(j["french"])
    cs = j["nuestro"].corr(j["french"], method="spearman")
    print(f"  correlación Pearson  : {c:+.3f}")
    print(f"  correlación Spearman : {cs:+.3f}")
    for k, v in (("nuestro", j["nuestro"]), ("french", j["french"])):
        m, s, sh = ann(v)
        print(f"  {k:8s} anual {m:+.2%}  vol {s:.2%}  sharpe {sh:+.2f}  t {tstat(v):+.2f}")
    p2 = bool(c > 0.50)
    print(f"\n  P2 {'SE CUMPLE' if p2 else 'FALLA'}: correlación {c:+.3f} vs umbral 0.50")

    print("\n=== VEREDICTO (P3) ===")
    if p1 and p2:
        print("  El código mide lo mismo que la literatura Y el factor está apagado")
        print("  en esta ventana. El cero de E8 es un hallazgo, no un bug.")
    elif p2 and not p1:
        print("  El código es correcto pero el momentum SÍ pagaba en la ventana:")
        print("  entonces el problema es nuestro universo (S&P 500 grande), no el")
        print("  método. Revisar por qué el universo grande no lo captura.")
    elif p1 and not p2:
        print("  El factor está apagado, pero nuestro spread NO se parece al")
        print("  publicado. Dos causas posibles y hay que separarlas: definición")
        print("  distinta del score, o un error de construcción.")
    else:
        print("  Ni coincide ni el factor está apagado: lo más probable es un error")
        print("  nuestro. Antes de cualquier conclusión, depurar el pipeline.")


if __name__ == "__main__":
    main()
