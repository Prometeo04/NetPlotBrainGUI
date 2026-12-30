"""E9b — ¿la gestión por volatilidad sirve para una cartera LARGO-SOLO?

Por qué este experimento y no el que iba a escribir primero:

Barroso y Santa-Clara, y después Cederburg y coautores con pruebas en tiempo
real, muestran que escalar el momentum por su volatilidad casi duplica el
Sharpe (0.49 -> 0.92). Pero Daniel y Moskowitz muestran de qué está hecho el
desastre que esa técnica evita: del LADO CORTO. En 1932 el mercado subió 82%,
los ganadores +32% y los perdedores +232%. En 2009, mercado +26%, ganadores
+8%, perdedores +163%. La pata larga nunca perdió dinero.

Un ranking largo-solo de los 10 mejores NO tiene pata corta, así que puede que
no tenga el riesgo que la técnica arregla. Eso es lo que se mide aquí.

PREDICCIONES REGISTRADAS ANTES DE CORRER:
  P1 CONTROL. Sobre WML (D10-D1) el escalado mejorará el Sharpe de forma
     ESTADÍSTICAMENTE significativa (prueba pareada de Ledoit-Wolf, la misma de
     E7, no un umbral inventado) y además aplastará la cola: peor mes y
     curtosis bajan. Si NO lo reproducimos, el error es nuestro y P2 no vale.
  P2 LA PREGUNTA. Sobre D10 largo-solo la mejora será mucho menor que en WML.
  P3 EPISODIOS. En 1932 y 2009, WML se hundirá y D10 no perderá dinero.
  P4 EL LISTÓN REAL. D10 contra el MERCADO, no contra cero: la alternativa de
     Segobia es tener el índice. Sin predicción: es medición pura.

Además, al construir el módulo apareció un caveat que aquí se reporta en vez de
esconderse: con tope de apalancamiento flojo el escalado DESESTABILIZA en vez
de estabilizar. Por eso se barren varios topes y no se elige uno a conveniencia.

Uso:  python -u scripts/run_e9b_volmanaged.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aria.data.famafrench_v1 import (  # noqa: E402
    block_titles, download, inspect, parse_daily, parse_monthly,
)
from aria.features.volmanaged_v1 import (  # noqa: E402
    episode, summary, vol_forecast, vol_scaled,
)

try:  # la prueba pareada que construimos en E7
    from aria.validation.significance_v1 import paired_sharpe_difference
except Exception:  # pragma: no cover
    paired_sharpe_difference = None

CACHE = ROOT / "data" / "cache"
TOPES = [1.5, 2.0, 3.0, 5.0, None]
MESES = 12
EPISODIOS = [("crash 1932", "1932-07-01", "1932-08-31"),
             ("crash 2009", "2009-03-01", "2009-05-31"),
             ("covid 2020", "2020-03-01", "2020-06-30")]


def fetch(name: str, refresh: bool = False) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"ff_{name}.csv"
    if refresh or not f.exists():
        print(f"descargando {name}...")
        f.write_text(download(name), encoding="utf-8")
    return f.read_text(encoding="utf-8")


def read(name: str, freq: str = "M", block: int = 0, refresh: bool = False):
    txt = fetch(name, refresh)
    try:
        return (parse_monthly if freq == "M" else parse_daily)(txt, block=block)
    except (ValueError, IndexError) as e:
        print(f"\n!!! no se pudo leer {name}: {e}\n--- diagnóstico ---")
        print(inspect(txt))
        sys.exit(1)


def barrido(monthly: pd.Series, daily: pd.Series, etiqueta: str
            ) -> tuple[pd.DataFrame, dict]:
    """Original vs escalada para cada tope. Devuelve (tabla, series)."""
    f = vol_forecast(daily, pd.DatetimeIndex(monthly.index))
    orig = monthly.reindex(f.dropna().index).dropna()
    filas = [summary(orig, f"{etiqueta} original")]
    series = {"original": orig}
    for tope in TOPES:
        s, w = vol_scaled(monthly, f, max_leverage=tope)
        r = summary(s, f"{etiqueta} escalada tope={tope or 'sin'}")
        r["w_medio"], r["w_max"] = w.mean(), w.max()
        filas.append(r)
        series[f"tope={tope or 'sin'}"] = s
    return pd.DataFrame(filas), series


def contraste(tabla: pd.DataFrame, series: dict, etiqueta: str) -> dict:
    """Mejor escalada contra la original, con prueba pareada y cola."""
    orig_row, orig = tabla.iloc[0], series["original"]
    k = int(tabla.iloc[1:]["sharpe"].idxmax())
    best_row = tabla.loc[k]
    best = series[list(series)[k]]
    d_sharpe = best_row["sharpe"] - orig_row["sharpe"]
    out = {"etiqueta": etiqueta, "sharpe_orig": orig_row["sharpe"],
           "sharpe_mejor": best_row["sharpe"], "d_sharpe": d_sharpe,
           "config": best_row["serie"],
           "d_peor_mes": best_row["peor_mes"] - orig_row["peor_mes"],
           "d_curtosis": best_row["curtosis_exc"] - orig_row["curtosis_exc"],
           "p": float("nan")}
    if paired_sharpe_difference is not None:
        j = pd.concat([best.rename("a"), orig.rename("b")], axis=1,
                      join="inner").dropna()
        try:
            # la firma exacta puede variar; se pasan sólo los kwargs admitidos
            import inspect as _ins

            kw = {}
            params = _ins.signature(paired_sharpe_difference).parameters
            for nombre, valor in (("periods_per_year", MESES),
                                  ("periods", MESES), ("ppy", MESES)):
                if nombre in params:
                    kw[nombre] = valor
                    break
            r = paired_sharpe_difference(j["a"].values, j["b"].values, **kw)
            d = r if isinstance(r, dict) else getattr(r, "__dict__", {})
            for clave in ("p_value_two_sided", "p_value", "pvalue"):
                if clave in d:
                    out["p"] = float(d[clave])
                    break
        except Exception as e:
            print(f"  (prueba pareada no disponible: {type(e).__name__}: {e})")
    return out


def informe(c: dict) -> None:
    pt = "no disponible" if pd.isna(c["p"]) else f"{c['p']:.3f}"
    print(f"\n  mejor configuración: {c['config']}")
    print(f"  Sharpe {c['sharpe_orig']:+.3f} -> {c['sharpe_mejor']:+.3f} "
          f"(diferencia {c['d_sharpe']:+.3f}, p={pt})")
    print(f"  peor mes {c['d_peor_mes']:+.1%} | curtosis {c['d_curtosis']:+.1f}")


def muestra(df: pd.DataFrame) -> str:
    cols = [c for c in ["serie", "meses", "anual", "vol", "sharpe", "t",
                        "asimetría", "curtosis_exc", "peor_mes", "max_dd",
                        "w_medio", "w_max"] if c in df.columns]
    return df[cols].round(3).to_string(index=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--desde", default=None, help="recorta la muestra, p.ej. 2015")
    a = ap.parse_args()

    dec_m = read("momentum_deciles", "M").dropna(how="all")
    dec_d = read("momentum_deciles_daily", "D").dropna(how="all")
    print(f"deciles mensuales: {dec_m.shape}  {dec_m.index[0]:%Y-%m} a {dec_m.index[-1]:%Y-%m}")
    print(f"deciles diarios  : {dec_d.shape}  {dec_d.index[0]:%Y-%m-%d} a {dec_d.index[-1]:%Y-%m-%d}")
    print(f"bloque usado: {block_titles(fetch('momentum_deciles'))[0][:50]!r}")

    if a.desde:
        dec_m = dec_m[dec_m.index.year >= int(a.desde)]
        dec_d = dec_d[dec_d.index.year >= int(a.desde)]
        print(f"muestra recortada desde {a.desde}")

    d10_m, d1_m = dec_m.iloc[:, -1], dec_m.iloc[:, 0]
    d10_d, d1_d = dec_d.iloc[:, -1], dec_d.iloc[:, 0]
    wml_m, wml_d = (d10_m - d1_m).dropna(), (d10_d - d1_d).dropna()

    print("\n" + "=" * 70)
    print("=== 1. CONTROL: WML = D10 - D1 (lo que miden los papers) ===")
    t_wml, s_wml = barrido(wml_m, wml_d, "WML")
    print(muestra(t_wml))
    c_wml = contraste(t_wml, s_wml, "WML")
    informe(c_wml)
    cola_ok = bool(c_wml["d_peor_mes"] > 0 and c_wml["d_curtosis"] < 0)
    sig_ok = bool(pd.notna(c_wml["p"]) and c_wml["p"] < 0.05)
    p1 = bool(c_wml["d_sharpe"] > 0 and cola_ok and sig_ok)
    if pd.isna(c_wml["p"]):
        print("  P1 INDETERMINADA: falta la prueba pareada "
              "(¿está aria/validation/significance_v1.py?)")
        print(f"    Sharpe {'sube' if c_wml['d_sharpe'] > 0 else 'no sube'}, "
              f"cola {'mejora' if cola_ok else 'no mejora'}")
    else:
        print(f"  P1 {'SE CUMPLE' if p1 else 'FALLA'}: "
              + ("reproducimos el efecto publicado (Sharpe y cola)" if p1 else
                 "NO lo reproducimos entero; sospechar del código antes de seguir"))

    print("\n" + "=" * 70)
    print("=== 2. LA PREGUNTA: D10 largo-solo (lo que tendría Segobia) ===")
    t_d10, s_d10 = barrido(d10_m, d10_d, "D10")
    print(muestra(t_d10))
    c_d10 = contraste(t_d10, s_d10, "D10")
    informe(c_d10)
    if c_wml["d_sharpe"] != 0:
        ratio = c_d10["d_sharpe"] / c_wml["d_sharpe"]
        print(f"\n  la mejora en largo-solo es {ratio:.0%} de la del largo-corto")
        p2 = bool(ratio < 0.5)  # criterio único; la p se reporta aparte
        print(f"  P2 {'SE CUMPLE' if p2 else 'FALLA'}: "
              + ("la técnica NO se transfiere bien al largo-solo"
                 if p2 else "SÍ se transfiere; habría que adoptarla igual"))
        if pd.notna(c_d10["p"]):
            print(f"  (la mejora en D10 {'es' if c_d10['p'] < 0.05 else 'NO es'} "
                  f"significativa por su cuenta, p={c_d10['p']:.3f})")
        if not p1:
            print("  (ojo: P1 no se cumplió, así que P2 no es concluyente)")

    print("\n" + "=" * 70)
    print("=== 3. EPISODIOS: ¿de quién es el desastre? ===")
    filas = []
    for nombre, i, f_ in EPISODIOS:
        filas.append({"episodio": nombre, "D10 (largo)": episode(d10_m, i, f_),
                      "D1 (corto)": episode(d1_m, i, f_),
                      "WML (largo-corto)": episode(wml_m, i, f_)})
    ep = pd.DataFrame(filas)
    print(ep.set_index("episodio").map(lambda x: f"{x:+.1%}" if pd.notna(x) else "—")
          .to_string())
    d10_ok = all(ep.loc[ep.episodio.isin(["crash 1932", "crash 2009"]),
                        "D10 (largo)"].dropna() > -0.05)
    wml_mal = any(ep.loc[ep.episodio.isin(["crash 1932", "crash 2009"]),
                         "WML (largo-corto)"].dropna() < -0.20)
    print(f"\n  P3 {'SE CUMPLE' if (d10_ok and wml_mal) else 'FALLA'}: "
          f"la pata larga {'aguanta' if d10_ok else 'NO aguanta'} y "
          f"WML {'se hunde' if wml_mal else 'no se hunde'}")

    print("\n" + "=" * 70)
    print("=== 4. EL LISTÓN REAL: D10 contra el mercado ===")
    ff = read("research_factors", "M").dropna(how="all")
    mkt = (ff["Mkt-RF"] + ff["RF"]).rename("mercado")
    for etiqueta, y0 in (("muestra completa", 0), ("2015 en adelante", 2015)):
        j = pd.concat([d10_m.rename("D10"), mkt], axis=1, join="inner").dropna()
        j = j[j.index.year >= y0]
        if len(j) < 24:
            continue
        print(f"\n  --- {etiqueta} ({len(j)} meses) ---")
        print(muestra(pd.DataFrame([summary(j["D10"], "D10 momentum"),
                                    summary(j["mercado"], "mercado"),
                                    summary(j["D10"] - j["mercado"], "D10 - mercado")])))
    print("\n  Si 'D10 - mercado' no es claramente positivo en 2015 en adelante,")
    print("  el ranking de los 10 mejores no le gana a comprar el índice.")


if __name__ == "__main__":
    main()
