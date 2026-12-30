"""Universo multiactivo para el ranking transversal.

Estructura tomada de Asness, Moskowitz y Pedersen ("Value and Momentum
Everywhere"): índices de países, divisas, renta fija y materias primas. Ellos
usan futuros (18 + 10 + 10 + 27 = 65 instrumentos); aquí se usan ETFs porque
son lo que Segobia puede operar de verdad.

Diferencias respecto al paper, declaradas:
  - ETFs, no futuros: historia más corta y con gastos de gestión dentro.
  - Menos instrumentos por clase.
  - Los ETFs apalancados o inversos quedan fuera: su decaimiento por
    recomposición diaria rompe cualquier medición de momentum.
  - Se añaden sectores de EE.UU., que el paper no tiene como clase aparte. Van
    marcados para poder excluirlos: están muy correlacionados con el índice y
    podrían inflar la amplitud contada sin añadir amplitud real.

SHARPE PUBLICADO POR CLASE (AMP, largo-corto, para fijar expectativas):
  índices de países 0.73 | materias primas 0.53 | divisas 0.34
  RENTA FIJA 0.06  <- la más débil, con diferencia
  todas combinadas 0.67 | correlación media entre clases 0.21
"""
from __future__ import annotations

# clase -> tickers. La historia real de cada uno la reporta el script;
# no se fijan fechas de inicio aquí para no equivocarse de memoria.
UNIVERSE: dict[str, list[str]] = {
    "equity_region": [
        "SPY", "QQQ", "IWM", "MDY",          # EE.UU. por tamaño
        "EFA", "VGK", "EWJ", "EEM", "EWZ",   # desarrollado y emergente
        "EWY", "EWT", "EWU", "EWG", "EWC", "EWA", "INDA",
    ],
    "fixed_income": [
        "TLT", "IEF", "SHY",                 # Tesoro por duración
        "LQD", "HYG", "EMB", "TIP", "AGG", "MBB",
    ],
    "commodity": [
        "GLD", "SLV", "USO", "UNG", "DBC", "DBA", "DBB", "GDX", "PPLT",
    ],
    "currency": [
        "FXE", "FXY", "FXB", "FXF", "FXA", "FXC", "UUP",
    ],
    "real_assets": [
        "VNQ", "IYR", "RWX",
    ],
    # Marcados aparte: altamente correlacionados con SPY. Excluibles con
    # --sin-sectores para ver si la amplitud sobrevive sin ellos.
    "us_sector": [
        "XLE", "XLF", "XLK", "XLV", "XLI", "XLP", "XLU", "XLY", "XLB",
    ],
}

CORE_CLASSES = ("equity_region", "fixed_income", "commodity", "currency",
                "real_assets")

# Referencias publicadas, para comparar en vez de celebrar
AMP_SHARPE = {"equity_region": 0.73, "commodity": 0.53, "currency": 0.34,
              "fixed_income": 0.06, "combined": 0.67}
AMP_CROSS_CLASS_CORR = 0.21


def tickers(include_sectors: bool = True) -> list[str]:
    cls = list(UNIVERSE) if include_sectors else list(CORE_CLASSES)
    out: list[str] = []
    for c in cls:
        out.extend(UNIVERSE.get(c, []))
    return sorted(set(out))


def class_of(ticker: str) -> str:
    for c, ts in UNIVERSE.items():
        if ticker in ts:
            return c
    return "unknown"


def class_map(tickers_: list[str]) -> dict[str, str]:
    return {t: class_of(t) for t in tickers_}
