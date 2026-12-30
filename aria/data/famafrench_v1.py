"""Lector de la Kenneth French Data Library (gratuita, mensual desde 1927).

Sirve para VALIDAR nuestro pipeline contra las series que usa la literatura:
si nuestro spread de deciles correlaciona con el UMD publicado, el código mide
lo que cree medir; si no correlaciona, hay un error y no un hallazgo.

Los CSV de French tienen tres trampas:
  1. preámbulo de texto antes de los datos
  2. VARIAS tablas en un mismo archivo (value-weighted, equal-weighted, ...)
  3. los factores ANUALES van pegados al final de los mensuales, con fecha de
     4 dígitos en vez de 6 -> hay que filtrar por longitud de fecha
Además los valores vienen en PORCENTAJE y los faltantes como -99.99 / -999.
"""
from __future__ import annotations

import io
import re
import urllib.request
import zipfile

import pandas as pd

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp"
DATASETS = {
    "momentum_factor": "F-F_Momentum_Factor_CSV.zip",
    "momentum_deciles": "10_Portfolios_Prior_12_2_CSV.zip",
    "research_factors": "F-F_Research_Data_Factors_CSV.zip",
    # Diarios: hacen falta para estimar la volatilidad como en la literatura
    # (126 días hábiles previos), no con 6 observaciones mensuales.
    "momentum_factor_daily": "F-F_Momentum_Factor_daily_CSV.zip",
    "momentum_deciles_daily": "10_Portfolios_Prior_12_2_Daily_CSV.zip",
}
MISSING = (-99.99, -999.0, -99.99e0)
# Tolerante: comillas opcionales, espacios, y separador coma O espacios.
# Mensual = 6 dígitos (YYYYMM), diario = 8 (YYYYMMDD). Son excluyentes: tras
# 6 dígitos de una fecha diaria vienen 2 más, no un separador.
_MONTH = re.compile(r'^\s*"?(\d{6})"?\s*[,\s]')
_DAY = re.compile(r'^\s*"?(\d{8})"?\s*[,\s]')
_PAT = {"M": _MONTH, "D": _DAY}


def download(name: str, timeout: int = 60) -> str:
    """Descarga y descomprime un dataset; devuelve el texto del CSV."""
    if name not in DATASETS:
        raise KeyError(f"dataset desconocido: {name}; opciones: {list(DATASETS)}")
    url = f"{BASE}/{DATASETS[name]}"
    with urllib.request.urlopen(url, timeout=timeout) as r:
        raw = r.read()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        inner = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not inner:
            raise ValueError(f"el zip no trae CSV: {z.namelist()}")
        return z.read(inner[0]).decode("latin-1")


def _split_row(line: str) -> list[str]:
    """Separa por comas; si no hay comas, por espacios (algunos archivos)."""
    parts = line.split(",") if "," in line else line.split()
    return [p.strip().strip('"') for p in parts]


def _blocks(text: str, freq: str = "M") -> list[list[str]]:
    """Agrupa tramos de filas mensuales.

    Las líneas en blanco se DESCARTAN antes de agrupar. El archivo real de
    French viene a doble espacio (un blanco entre cada par de líneas, también
    entre las filas de datos), así que un blanco no separa nada y usarlo como
    separador hacía que ninguna racha llegara al mínimo. Lo que separa dos
    tablas es una línea de texto (el título), no un hueco.

    Cada bloque es [título?, cabecera?, fila, fila, ...].
    """
    pat = _PAT[freq]
    lines = [x for x in text.splitlines() if x.strip()]
    is_m = [bool(pat.match(x)) for x in lines]
    out, i, n, prev_end = [], 0, len(lines), 0
    while i < n:
        if not is_m[i]:
            i += 1
            continue
        j = i
        while j < n and is_m[j]:
            j += 1
        if j - i >= 5:
            # arrastra hasta 3 líneas previas (título y cabecera) sin invadir
            # el bloque anterior
            out.append(lines[max(prev_end, i - 3):j])
            prev_end = j
        i = j
    return out


def parse_table(text: str, block: int = 0, freq: str = "M") -> pd.DataFrame:
    """Lee un bloque como DataFrame en TANTO POR UNO.

    freq="M" indexa por fin de mes; freq="D" por día.
    block=0 es la primera tabla (en los archivos de carteras, la value-weighted).
    Los datos anuales del final se descartan porque su fecha tiene 4 dígitos.
    """
    pat = _PAT[freq]
    bs = _blocks(text, freq)
    if not bs:
        raise ValueError("no se encontró ningún bloque de datos mensuales")
    if block >= len(bs):
        raise IndexError(f"el archivo tiene {len(bs)} bloques; se pidió el {block}")
    lines = bs[block]
    first = next(i for i, x in enumerate(lines) if pat.match(x))
    header = lines[first - 1] if first else ""
    cols = _split_row(header)[1:] if first else []
    rows, idx = [], []
    for line in lines[first:]:
        m = pat.match(line)
        if not m:
            continue  # fila anual o basura: fuera
        vals = _split_row(line)[1:]
        idx.append(pd.Period(m.group(1), freq="M").to_timestamp("M")
                   if freq == "M" else pd.Timestamp(m.group(1)))
        rows.append([float(v) if v not in ("", None) else float("nan")
                     for v in vals])
    cols = [c for c in cols if c != ""]
    if not cols or len(cols) != len(rows[0]):
        cols = [f"c{i}" for i in range(len(rows[0]))]
    df = pd.DataFrame(rows, index=pd.DatetimeIndex(idx), columns=cols)
    for bad in MISSING:
        df = df.mask((df - bad).abs() < 1e-6)
    return df / 100.0  # de porcentaje a tanto por uno


def parse_monthly(text: str, block: int = 0) -> pd.DataFrame:
    return parse_table(text, block, "M")


def parse_daily(text: str, block: int = 0) -> pd.DataFrame:
    return parse_table(text, block, "D")


def n_blocks(text: str, freq: str = "M") -> int:
    return len(_blocks(text, freq))


def block_titles(text: str, freq: str = "M") -> list[str]:
    """Título de cada tabla.

    French no deja línea en blanco entre el título y la cabecera, así que el
    título es la primera línea del bloque que no es ni fila de datos ni
    cabecera de columnas (las cabeceras empiezan por coma).
    """
    titles = []
    for b in _blocks(text, freq):
        t = ""
        for line in b:
            if _PAT[freq].match(line):
                break
            st = line.strip()
            if st and not st.startswith(",") and not st.startswith('"'):
                t = st  # el último candidato antes de los datos es el título
        titles.append(t)
    return titles


def inspect(text: str, n: int = 18) -> str:
    """Diagnóstico: muestra el archivo tal cual es, para depurar el formato."""
    lines = text.splitlines()
    out = [f"líneas totales: {len(lines)}",
           f"filas que parecen mensuales: {sum(bool(_MONTH.match(x)) for x in lines)}",
           f"filas que parecen diarias : {sum(bool(_DAY.match(x)) for x in lines)}",
           f"bloques mensuales: {len(_blocks(text, 'M'))}  "
           f"diarios: {len(_blocks(text, 'D'))}", "", "primeras líneas (repr):"]
    out += [f"  [{i:3d}] {lines[i]!r}" for i in range(min(n, len(lines)))]
    mid = [i for i, x in enumerate(lines) if _MONTH.match(x) or _DAY.match(x)]
    if mid:
        out += ["", f"primera fila de datos en la línea {mid[0]}:",
                f"  {lines[mid[0]]!r}"]
    return "\n".join(out)
