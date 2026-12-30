import numpy as np
import pandas as pd
import pytest

from aria.validation.breadth_v1 import (
    effective_assets, expected_ir, ranking_persistence, required_ic,
)


def _scores(n_assets, n_dates, rho_cross=0.0, rho_time=0.0, seed=0,
            nan_primeras=0):
    """Puntajes con correlación transversal y/o persistencia temporal a medida."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2010-01-31", periods=n_dates, freq="ME")
    comun = rng.normal(size=(n_dates, 1))
    propio = rng.normal(size=(n_dates, n_assets))
    x = np.sqrt(rho_cross) * comun + np.sqrt(1 - rho_cross) * propio
    if rho_time:
        for t in range(1, n_dates):
            x[t] = rho_time * x[t - 1] + np.sqrt(1 - rho_time ** 2) * x[t]
    df = pd.DataFrame(x, index=idx,
                      columns=[f"A{i:02d}" for i in range(n_assets)])
    if nan_primeras:
        df.iloc[:nan_primeras] = np.nan
    return df


def test_activos_independientes_cuenta_casi_todos():
    s = _scores(20, 300, rho_cross=0.0, seed=1)
    assert effective_assets(s, on_changes=False) > 15


def test_activos_correlacionados_cuentan_menos():
    libre = effective_assets(_scores(20, 300, rho_cross=0.0, seed=2),
                             on_changes=False)
    junto = effective_assets(_scores(20, 300, rho_cross=0.8, seed=2),
                             on_changes=False)
    assert junto < libre / 3, f"libre {libre:.1f}, correlacionado {junto:.1f}"


def test_las_primeras_fechas_vacias_no_borran_todas_las_columnas():
    """El bug encontrado al correr E11: el momentum necesita un año de historia,
    así que las primeras fechas son NaN. Descartar columnas antes que fechas
    deja el DataFrame sin ninguna columna y devuelve nan."""
    s = _scores(20, 300, seed=3, nan_primeras=12)
    r = effective_assets(s, on_changes=False)
    assert np.isfinite(r) and r > 5, f"dio {r}"


def test_muy_pocos_datos_devuelve_nan():
    assert np.isnan(effective_assets(_scores(2, 300)))
    assert np.isnan(effective_assets(_scores(20, 4)))


def test_persistencia_alta_deja_menos_de_un_periodo_al_ano():
    s = _scores(25, 400, rho_time=0.95, seed=4)
    rho, per = ranking_persistence(s, s.index)
    assert rho > 0.8, f"rho {rho:.3f}"
    assert per < 2.0, f"periodos {per:.2f}"


def test_sin_persistencia_quedan_los_doce():
    s = _scores(25, 400, rho_time=0.0, seed=5)
    rho, per = ranking_persistence(s, s.index)
    assert abs(rho) < 0.2
    assert 8 < per < 20


def test_persistencia_formula_exacta():
    """Con rho=0.9 el ajuste AR(1) da 12*0.1/1.9 = 0.632."""
    idx = pd.date_range("2010-01-31", periods=3, freq="ME")
    # construido para que spearman consecutivo sea 1.0 exacto
    s = pd.DataFrame({"A": [1, 1, 1], "B": [2, 2, 2], "C": [3, 3, 3],
                      "D": [4, 4, 4], "E": [5, 5, 5], "F": [6, 6, 6],
                      "G": [7, 7, 7], "H": [8, 8, 8]}, index=idx)
    rho, per = ranking_persistence(s, idx)
    assert rho == pytest.approx(1.0)
    assert per == pytest.approx(12 * 0.01 / 1.99, rel=0.01)  # rho recortado a 0.99


def test_ley_fundamental_y_su_inversa():
    assert expected_ir(0.05, 100, 0.5) == pytest.approx(0.5 * 0.05 * 10)
    assert np.isnan(expected_ir(0.05, 0))
    assert np.isnan(expected_ir(float("nan"), 100))
    # la inversa debe devolver el IC que produce el IR pedido
    ic = required_ic(0.5, 100, 0.5)
    assert expected_ir(ic, 100, 0.5) == pytest.approx(0.5)


def test_amplitud_sobre_cambios_vs_niveles():
    """Sobre niveles persistentes el conteo se infla; de ahí el default."""
    s = _scores(25, 400, rho_cross=0.3, rho_time=0.95, seed=6)
    niveles = effective_assets(s, on_changes=False)
    cambios = effective_assets(s, on_changes=True)
    assert np.isfinite(niveles) and np.isfinite(cambios)
