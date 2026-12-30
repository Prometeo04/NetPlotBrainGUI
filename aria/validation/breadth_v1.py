"""Amplitud: cuántas apuestas INDEPENDIENTES hay de verdad.

La Ley Fundamental (IR = TC x IC x raiz(BR)) premia apuestas independientes, no
activos. Hay dos formas de inflar BR y las dos aparecen en este proyecto:

  1. CONTAR ACTIVOS CORRELACIONADOS. Cien acciones correlacionadas al 0.6 no
     son cien apuestas. Se corrige con los autovalores de la matriz de
     correlación, sobre los CAMBIOS del puntaje y no sobre sus niveles: la
     autocorrelación de los niveles infla el conteo (en E6 dio 13.0 contra
     23.9 de 25 según cuál se usara).

  2. CONTAR REBALANCEOS COMO APUESTAS NUEVAS. Un momentum de 12 meses comparte
     once doceavos de su ventana de formación con el del mes siguiente, así que
     el ranking apenas cambia. Multiplicar por 12 rebalanceos supone doce
     apuestas independientes al año cuando es casi una repetida.

ADVERTENCIA AL COMBINARLAS: aplicar los dos descuentos a la vez puede castigar
dos veces el mismo fenómeno. El número resultante es una cota inferior, y la
forma honesta de usarlo es contrastarlo con el exceso realmente observado, no
tomarlo como verdad.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

MONTHS = 12


def effective_assets(scores: pd.DataFrame, dates: pd.DatetimeIndex | None = None,
                     on_changes: bool = True, min_coverage: float = 0.8,
                     min_rows: int = 10) -> float:
    """Número efectivo de activos independientes, por autovalores.

    Descarta primero las FECHAS sin puntaje y sólo después las columnas: al
    revés se van todas las columnas, porque el momentum necesita un año de
    historia y las primeras fechas están vacías.
    """
    m = scores if dates is None else scores.loc[dates]
    m = m.loc[m.notna().mean(axis=1) > min_coverage]
    m = m.dropna(axis=1, how="any")
    if m.shape[1] < 3 or len(m) < min_rows:
        return float("nan")
    x = m.diff().dropna() if on_changes else m
    if len(x) < 3:
        return float("nan")
    c = x.corr().to_numpy()
    keep = np.isfinite(c).all(axis=1)
    c = c[keep][:, keep]
    if c.shape[0] < 2:
        return float("nan")
    lam = np.linalg.eigvalsh(c)
    lam = lam[lam > 1e-10]
    if lam.size == 0:
        return float("nan")
    return float(lam.sum() ** 2 / (lam ** 2).sum())


def ranking_persistence(scores: pd.DataFrame, dates: pd.DatetimeIndex,
                        min_assets: int = 8, min_coverage: float = 0.8,
                        periods_per_year: int = MONTHS) -> tuple[float, float]:
    """(rho, periodos independientes por año) del RANKING entre rebalanceos.

    rho es la correlación de rangos media entre fechas consecutivas. El ajuste
    de muestra efectiva de un AR(1) da P*(1-rho)/(1+rho): con rho=0.9 y doce
    rebalanceos quedan 0.63 periodos independientes al año, no doce.
    """
    m = scores.loc[dates]
    m = m.loc[m.notna().mean(axis=1) > min_coverage]
    rhos = []
    for a, b in zip(m.index[:-1], m.index[1:]):
        j = pd.concat([m.loc[a], m.loc[b]], axis=1).dropna()
        if len(j) >= min_assets:
            r = stats.spearmanr(j.iloc[:, 0], j.iloc[:, 1]).statistic
            if np.isfinite(r):
                rhos.append(r)
    if not rhos:
        return float("nan"), float("nan")
    rho = float(np.mean(rhos))
    rc = min(max(rho, -0.99), 0.99)
    return rho, periods_per_year * (1.0 - rc) / (1.0 + rc)


def expected_ir(ic: float, breadth_per_year: float,
                transfer_coefficient: float = 1.0) -> float:
    """IR = TC x IC x raiz(BR). BR es por AÑO y ya debe venir corregido."""
    if not np.isfinite(ic) or not np.isfinite(breadth_per_year) \
            or breadth_per_year <= 0:
        return float("nan")
    return transfer_coefficient * ic * np.sqrt(breadth_per_year)


def required_ic(target_ir: float, breadth_per_year: float,
                transfer_coefficient: float = 0.5) -> float:
    """Invierte la ley: qué IC haría falta para un IR objetivo."""
    den = transfer_coefficient * np.sqrt(breadth_per_year)
    return float(target_ir / den) if den > 0 else float("nan")
