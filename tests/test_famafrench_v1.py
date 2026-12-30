import numpy as np
import pandas as pd
import pytest

from aria.data.famafrench_v1 import (
    block_titles, download, n_blocks, parse_monthly,
)

# Reproduce las tres trampas del formato real: preámbulo, dos tablas,
# y factores ANUALES pegados al final de los mensuales.
FAKE = """This file was created by CMPT_ME_PRIOR_RETS using the 202412 CRSP database.

  Average Value Weighted Returns -- Monthly
,Lo PRIOR,PRIOR 2,Hi PRIOR
192701,  -1.11,   2.22,   3.33
192702,   0.50,  -0.25,   1.75
192703,   1.00,   1.00,   2.00
192704,   2.00,   0.00,  -1.00
192705, -99.99,   1.11,   2.22
192706,   0.10,   0.20,   0.30

  Average Equal Weighted Returns -- Monthly
,Lo PRIOR,PRIOR 2,Hi PRIOR
192701,   9.99,   8.88,   7.77
192702,   1.00,   2.00,   3.00
192703,   1.00,   2.00,   3.00
192704,   1.00,   2.00,   3.00
192705,   1.00,   2.00,   3.00
192706,   1.00,   2.00,   3.00

  Annual Factors: January-December
1927,  20.00,  10.00,  30.00
1928,  11.00,  12.00,  13.00
"""


def test_detecta_dos_bloques():
    assert n_blocks(FAKE) == 2


def test_titulos_de_bloque():
    t = block_titles(FAKE)
    assert "Value Weighted" in t[0]
    assert "Equal Weighted" in t[1]


def test_parsea_el_primer_bloque_en_tanto_por_uno():
    df = parse_monthly(FAKE, block=0)
    assert list(df.columns) == ["Lo PRIOR", "PRIOR 2", "Hi PRIOR"]
    assert len(df) == 6
    assert df.index[0] == pd.Timestamp("1927-01-31")  # fin de mes
    assert df.iloc[0, 0] == pytest.approx(-0.0111)    # -1.11% -> -0.0111
    assert df.iloc[0, 2] == pytest.approx(0.0333)


def test_descarta_los_anuales():
    """La trampa principal: 1927 y 1928 tienen fecha de 4 dígitos."""
    df = parse_monthly(FAKE, block=0)
    assert df.index.year.nunique() == 1
    assert len(df) == 6  # no 8
    assert not (df.abs() > 0.5).any().any()  # el 20.00 anual no entró


def test_faltantes_a_nan():
    df = parse_monthly(FAKE, block=0)
    assert np.isnan(df.loc[pd.Timestamp("1927-05-31"), "Lo PRIOR"])
    assert df.loc[pd.Timestamp("1927-05-31"), "PRIOR 2"] == pytest.approx(0.0111)


def test_segundo_bloque_es_otra_tabla():
    df = parse_monthly(FAKE, block=1)
    assert df.iloc[0, 0] == pytest.approx(0.0999)


def test_bloque_inexistente():
    with pytest.raises(IndexError):
        parse_monthly(FAKE, block=9)


def test_texto_sin_datos():
    with pytest.raises(ValueError):
        parse_monthly("solo texto\n\ny mas texto\n")


def test_dataset_desconocido():
    with pytest.raises(KeyError):
        download("no_existe")


# --- Variantes de formato ---------------------------------------------------
# La v1 falló con el archivo REAL porque validé el parser contra un mock que yo
# mismo inventé. Estas pruebas cubren variantes plausibles para que el parser
# no dependa de que el formato sea exactamente el que supuse.

PREAMBULO_LARGO = (
    "This file was created by CMPT_ME_PRIOR_RETS using the 202506 CRSP database. "
    "Prior return is measured from month -12 to -2. Missing data are indicated "
    "by -99.99 or -999. Copyright 2025 Kenneth R. French"
)


def _datos(sep=",", quote=False, n=8):
    out = []
    for k in range(n):
        d = f"1927{k + 1:02d}"
        d = f'"{d}"' if quote else d
        out.append(f"{d}{sep}{0.5 * k:8.2f}{sep}{1.0 * k:8.2f}")
    return out


def test_sin_linea_en_blanco_antes_de_los_datos():
    txt = "\n".join([PREAMBULO_LARGO, ",Mom,Otro"] + _datos())
    df = parse_monthly(txt)
    assert len(df) == 8
    assert list(df.columns) == ["Mom", "Otro"]


def test_preambulo_con_numeros_no_confunde():
    """'202506 CRSP' no debe tomarse por una fila mensual."""
    txt = "\n".join([PREAMBULO_LARGO, "", ",Mom,Otro"] + _datos())
    assert len(parse_monthly(txt)) == 8


def test_saltos_de_linea_windows():
    txt = "\r\n".join([PREAMBULO_LARGO, "", ",Mom,Otro"] + _datos()) + "\r\n"
    assert len(parse_monthly(txt)) == 8


def test_fechas_entre_comillas():
    txt = "\n".join([PREAMBULO_LARGO, "", ",Mom,Otro"] + _datos(quote=True))
    df = parse_monthly(txt)
    assert len(df) == 8
    assert df.index[0] == pd.Timestamp("1927-01-31")


def test_sin_cabecera_usa_nombres_genericos():
    txt = "\n".join([PREAMBULO_LARGO, ""] + _datos())
    df = parse_monthly(txt)
    assert len(df) == 8
    assert df.columns[0].startswith("c")


def test_dos_bloques_sin_blancos_intermedios():
    txt = "\n".join(
        [PREAMBULO_LARGO, "", "  Value Weighted", ",A,B"] + _datos()
        + ["  Equal Weighted", ",A,B"] + _datos()
    )
    assert n_blocks(txt) == 2
    t = block_titles(txt)
    assert "Value" in t[0] and "Equal" in t[1]


def test_inspect_describe_el_archivo():
    from aria.data.famafrench_v1 import inspect

    txt = "\n".join([PREAMBULO_LARGO, "", ",Mom,Otro"] + _datos())
    r = inspect(txt)
    assert "bloques mensuales: 1" in r
    assert "filas que parecen mensuales: 8" in r


# --- El formato REAL (confirmado con el archivo descargado) -----------------
# El archivo de French viene A DOBLE ESPACIO: hay una línea en blanco entre
# cada par de líneas, incluidas las filas de datos. La v2 detectaba 1196 filas
# mensuales y 0 bloques por eso.

def _doble_espacio(lineas: list[str]) -> str:
    return "\n\n".join(lineas) + "\n"


REAL = _doble_espacio(
    ["This file was created using the 202608 CRSP database.  It",
     "contains a momentum factor, constructed from six value-weight portfolios formed",
     "Prior return is measured from month -12 to - 2.  Firms in the low prior return",
     "    ,Mom   "]
    + [f"1927{m:02d},{0.57 + m:8.2f}" for m in range(1, 13)]
    + ["  Annual Factors: January-December "]
    + [f"{y},{10.0:8.2f}" for y in range(1927, 1935)]
)


def test_formato_real_a_doble_espacio():
    df = parse_monthly(REAL)
    assert len(df) == 12, "las 12 filas mensuales deben leerse pese a los blancos"
    assert list(df.columns) == ["Mom"]
    assert df.index[0] == pd.Timestamp("1927-01-31")
    assert df.iloc[0, 0] == pytest.approx(0.0157)


def test_formato_real_descarta_anuales():
    df = parse_monthly(REAL)
    assert df.index.year.nunique() == 1
    assert not (df.abs() > 0.5).any().any()


def test_formato_real_un_solo_bloque():
    assert n_blocks(REAL) == 1


# --- Diarios ---------------------------------------------------------------
# Hacen falta para estimar la volatilidad con 126 días hábiles, como la
# literatura, en vez de con 6 observaciones mensuales.

DIARIO = _doble_espacio(
    ["This file was created using the 202608 CRSP database.", "    ,Mom   "]
    + [f"192701{d:02d},{0.5 * d:8.2f}" for d in range(3, 29)]
)


def test_parsea_diario():
    from aria.data.famafrench_v1 import parse_daily

    df = parse_daily(DIARIO)
    assert len(df) == 26
    assert df.index[0] == pd.Timestamp("1927-01-03")
    assert df.iloc[0, 0] == pytest.approx(0.015)


def test_fecha_diaria_no_se_lee_como_mensual():
    """La trampa: 19270103 empieza por 192701. No debe colarse como mensual."""
    assert n_blocks(DIARIO, freq="M") == 0
    assert n_blocks(DIARIO, freq="D") == 1


def test_fecha_mensual_no_se_lee_como_diaria():
    assert n_blocks(REAL, freq="D") == 0
    assert n_blocks(REAL, freq="M") == 1
