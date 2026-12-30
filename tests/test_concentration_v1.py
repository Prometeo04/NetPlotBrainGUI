import numpy as np
import pandas as pd
import pytest

from aria.backtest.concentration_v1 import (
    ann, draw_paths, draw_summary, equal_weight_universe, rebalance_dates,
    top_n_path,
)


def _panel(n_assets=60, n_days=1500, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2015-01-02", periods=n_days)
    cols = [f"A{i:03d}" for i in range(n_assets)]
    r = rng.normal(0.0004, 0.015, (n_days, n_assets))
    return pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=idx, columns=cols)


def _scores_perfectos(panel, dates):
    """Puntaje = retorno FUTURO. Sirve para comprobar que la selección ordena bien;
    es mirar al futuro a propósito, sólo dentro de la prueba."""
    s = pd.DataFrame(np.nan, index=panel.index, columns=panel.columns)
    for a, b in zip(dates[:-1], dates[1:]):
        s.loc[a] = (panel.loc[b] / panel.loc[a] - 1.0).values
    return s


def test_rebalance_dates_trimestral_vs_mensual():
    idx = pd.bdate_range("2015-01-02", "2017-12-29")
    q, m = rebalance_dates(idx, "Q"), rebalance_dates(idx, "M")
    assert len(q) == 12 and len(m) == 36
    assert all(d in idx for d in q)
    # el último día hábil del trimestre, no el día natural
    assert q[0] == pd.Timestamp("2015-03-31")


def test_seleccion_ordena_bien():
    """Con puntaje perfecto, menos nombres debe dar MÁS retorno."""
    p = _panel()
    d = rebalance_dates(p.index, "Q")
    s = _scores_perfectos(p, d)
    r5 = top_n_path(p, s, 5, d)["returns"].mean()
    r20 = top_n_path(p, s, 20, d)["returns"].mean()
    r50 = top_n_path(p, s, 50, d)["returns"].mean()
    assert r5 > r20 > r50


def test_puntaje_aleatorio_no_bate_al_universo():
    """Control negativo: sin señal, el top-N no debe superar al peso igual."""
    p = _panel()
    d = rebalance_dates(p.index, "Q")
    rng = np.random.default_rng(3)
    s = pd.DataFrame(rng.normal(size=p.shape), index=p.index, columns=p.columns)
    top = top_n_path(p, s, 10, d)["returns"]
    uni = equal_weight_universe(p, d)
    j = pd.concat([top, uni], axis=1).dropna()
    # sin señal la diferencia media debe ser pequeña respecto a su propio ruido
    dif = j.iloc[:, 0] - j.iloc[:, 1]
    t = dif.mean() / (dif.std(ddof=1) / np.sqrt(len(dif)))
    assert abs(t) < 2.5, f"top-10 con puntaje aleatorio batió al universo, t={t:.2f}"


def test_costos_restan_y_escalan_con_la_rotacion():
    p = _panel()
    d = rebalance_dates(p.index, "Q")
    rng = np.random.default_rng(5)
    s = pd.DataFrame(rng.normal(size=p.shape), index=p.index, columns=p.columns)
    sin = top_n_path(p, s, 10, d, bps=0.0)
    con = top_n_path(p, s, 10, d, bps=40.0)
    assert con["returns"].mean() < sin["returns"].mean()
    # un puntaje aleatorio renueva casi toda la cartera cada vez
    assert sin["turnover"].mean() > 0.8
    caida = sin["returns"].mean() - con["returns"].mean()
    esperada = sin["turnover"].mean() * 2 * 40 / 10000
    assert caida == pytest.approx(esperada, rel=0.05)


def test_limite_de_rotacion_se_respeta():
    """Solactive cambia como máximo 60 de 180 nombres (33%) por rebalanceo.

    Universo grande a propósito: con 30 de 60 nombres la mitad coincide por
    azar y la rotación libre no llega a 0.8."""
    p = _panel(n_assets=300)
    d = rebalance_dates(p.index, "Q")
    rng = np.random.default_rng(7)
    s = pd.DataFrame(rng.normal(size=p.shape), index=p.index, columns=p.columns)
    libre = top_n_path(p, s, 30, d)
    topado = top_n_path(p, s, 30, d, max_turnover=1 / 3)
    assert libre["turnover"].iloc[1:].mean() > 0.8
    assert topado["turnover"].iloc[1:].max() <= 1 / 3 + 1e-9
    assert topado["n_medio"] == pytest.approx(30.0)


def test_mascara_de_universo_se_respeta():
    p = _panel()
    d = rebalance_dates(p.index, "Q")
    s = _scores_perfectos(p, d)
    permitidos = p.columns[:20]
    m = pd.DataFrame(False, index=p.index, columns=p.columns)
    m[permitidos] = True
    res = top_n_path(p, s, 25, d, mask=m)
    assert res["returns"].empty, "no debería formar cartera de 25 con 20 permitidos"
    res2 = top_n_path(p, s, 10, d, mask=m)
    assert len(res2["returns"]) > 0


def test_dispersion_de_riqueza_crece_al_concentrar():
    """EL punto del experimento, medido en la magnitud correcta."""
    # universo amplio: el quintil debe tener al menos 1.5xN para N=50
    p = _panel(n_assets=600)
    d = rebalance_dates(p.index, "Q")
    rng = np.random.default_rng(9)
    s = pd.DataFrame(rng.normal(size=p.shape), index=p.index, columns=p.columns)
    r = {}
    for n in (5, 50):
        dr = draw_paths(p, s, n, d, n_draws=150, seed=1)
        r[n] = draw_summary(dr, 4)["final_cv"]
    assert r[5] > r[50] * 1.5, f"la dispersión de riqueza no creció: {r}"


def test_la_dispersion_del_sharpe_NO_depende_de_N():
    """Hallazgo al construir esto, contra mi propia expectativa.

    El Sharpe es invariante a escala: concentrar sube la volatilidad de la
    cartera pero sube igual el ruido de su media, y el cociente se compensa.
    Su dispersión va como 1/raiz(T), no con N. Por eso el experimento NO usa
    la dispersión del Sharpe como medida del costo de concentrar."""
    p = _panel(n_assets=600)
    d = rebalance_dates(p.index, "Q")
    rng = np.random.default_rng(9)
    s = pd.DataFrame(rng.normal(size=p.shape), index=p.index, columns=p.columns)
    sd = {n: draw_summary(draw_paths(p, s, n, d, n_draws=150, seed=1), 4)["sharpe_sd"]
          for n in (5, 50)}
    assert sd[5] < sd[50] * 1.5, f"inesperado: {sd}"


def test_draw_paths_forma_y_pool():
    p = _panel(n_assets=100)
    d = rebalance_dates(p.index, "Q")
    rng = np.random.default_rng(2)
    s = pd.DataFrame(rng.normal(size=p.shape), index=p.index, columns=p.columns)
    dr = draw_paths(p, s, 10, d, pool_frac=0.2, n_draws=50)
    assert dr.shape[1] == 50
    assert len(dr) == len(d) - 1


def test_ann_y_series_corta():
    r = pd.Series([0.02, -0.01, 0.03, 0.01, 0.00, 0.02],
                  index=pd.date_range("2020-03-31", periods=6, freq="QE"))
    m = ann(r, 4)
    assert m["periodos"] == 6 and m["sharpe"] > 0
    assert m["final"] == pytest.approx(float((1 + r).prod()))
    assert "sharpe" not in ann(r.iloc[:2], 4)


def test_pool_insuficiente_devuelve_vacio_no_dispersion_cero():
    """Bug encontrado al correrlo: sortear 100 nombres de un pool de 66 devuelve
    siempre el mismo conjunto y reporta dispersión 0.000, que se lee como
    'no hay dispersión' cuando significa 'no se puede medir'."""
    p = _panel(n_assets=100)
    d = rebalance_dates(p.index, "Q")
    rng = np.random.default_rng(4)
    s = pd.DataFrame(rng.normal(size=p.shape), index=p.index, columns=p.columns)
    # quintil superior de 100 = 20 nombres; pedir 30 no es medible
    assert draw_paths(p, s, 30, d, pool_frac=0.2, n_draws=20).empty
    # pedir 10 sí (pool 20 >= 1.5*10)
    assert not draw_paths(p, s, 10, d, pool_frac=0.2, n_draws=20).empty


def test_draw_summary_compara_contra_la_referencia():
    """La pregunta del inversor es la riqueza final, no el retorno medio."""
    idx = pd.date_range("2020-03-31", periods=12, freq="QE")
    dr = pd.DataFrame({0: [0.05] * 12, 1: [-0.01] * 12}, index=idx)
    bench = pd.Series([0.02] * 12, index=idx)
    s = draw_summary(dr, 4, bench=bench)
    assert s["periodos"] == 12
    assert s["bench_final"] == pytest.approx(float((1 + bench).prod()))
    assert s["prob_peor_que_universo"] == pytest.approx(0.5)
    # sin referencia, no inventa la columna
    assert "prob_peor_que_universo" not in draw_summary(dr, 4)


def test_periodos_distintos_falsean_la_riqueza_final():
    """Bug encontrado al correrlo con datos reales: una N que descarta fechas
    cubre menos periodos, y su riqueza final sale más baja sin ser peor. Por eso
    el experimento recorta todas las N a las fechas comunes."""
    idx = pd.date_range("2020-03-31", periods=12, freq="QE")
    largo = pd.DataFrame({0: [0.05] * 12}, index=idx)
    corto = largo.iloc[:6]
    assert (draw_summary(corto, 4)["final_p50"]
            < draw_summary(largo, 4)["final_p50"])
    # sobre las fechas comunes dejan de diferir
    assert (draw_summary(largo.loc[corto.index], 4)["final_p50"]
            == pytest.approx(draw_summary(corto, 4)["final_p50"]))


# --- Pesos por volatilidad inversa (multiactivo) ----------------------------

def test_inv_vol_pesa_mas_al_activo_tranquilo():
    from aria.backtest.concentration_v1 import inv_vol_weights

    idx = pd.bdate_range("2020-01-01", periods=200)
    rng = np.random.default_rng(1)
    p = pd.DataFrame({
        "BONO": 100 * np.exp(np.cumsum(rng.normal(0, 0.003, 200))),
        "ACC": 100 * np.exp(np.cumsum(rng.normal(0, 0.018, 200))),
    }, index=idx)
    w = inv_vol_weights(p, idx[-1], ["BONO", "ACC"])
    assert w.sum() == pytest.approx(1.0)
    assert w["BONO"] > w["ACC"] * 3, "el de baja volatilidad debe pesar mucho más"


def test_inv_vol_es_causal():
    """El peso de una fecha no puede usar datos posteriores a ella."""
    from aria.backtest.concentration_v1 import inv_vol_weights

    idx = pd.bdate_range("2020-01-01", periods=300)
    rng = np.random.default_rng(2)
    base = pd.DataFrame({c: 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 300)))
                         for c in ("A", "B")}, index=idx)
    corte = idx[150]
    w1 = inv_vol_weights(base, corte, ["A", "B"])
    alterado = base.copy()
    alterado.loc[alterado.index > corte, "A"] *= 3.0  # caos POSTERIOR
    w2 = inv_vol_weights(alterado, corte, ["A", "B"])
    assert w1["A"] == pytest.approx(w2["A"]), "el peso miró al futuro"


def test_invvol_cambia_el_resultado_en_universo_mixto():
    """Si no cambiara nada, el escalado no serviría para nada."""
    idx = pd.bdate_range("2015-01-02", periods=900)
    rng = np.random.default_rng(3)
    cols = [f"V{i}" for i in range(6)] + [f"Q{i}" for i in range(6)]
    sig = [0.020] * 6 + [0.004] * 6  # seis volátiles, seis tranquilos
    p = pd.DataFrame(100 * np.exp(np.cumsum(
        rng.normal(0.0003, sig, (900, 12)), axis=0)), index=idx, columns=cols)
    d = rebalance_dates(idx, "M")
    sc = pd.DataFrame(rng.normal(size=p.shape), index=idx, columns=cols)
    eq = top_n_path(p, sc, 6, d, weights="equal")["returns"]
    iv = top_n_path(p, sc, 6, d, weights="invvol")["returns"]
    assert iv.std() < eq.std() * 0.8, "invvol debería bajar la volatilidad"


def test_weights_invalido_se_rechaza():
    p = _panel(n_assets=20)
    d = rebalance_dates(p.index, "Q")
    sc = pd.DataFrame(0.0, index=p.index, columns=p.columns)
    with pytest.raises(ValueError):
        top_n_path(p, sc, 5, d, weights="riskparity")
