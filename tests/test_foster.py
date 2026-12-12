"""Modèle de Foster ajusté sur une Zth (model/foster.py)."""
import numpy as np
import pytest

from model import document, foster
from model.calibration import AxisCalibration

R = np.array([0.02, 0.08, 0.15, 0.10])          # K/W
TAU = np.array([2e-4, 3e-3, 2e-2, 0.15])         # s


def zth(t, r=R, tau=TAU):
    t = np.asarray(t, float)
    return np.sum(r * (1 - np.exp(-t[:, None] / tau)), axis=1)


def test_retrouve_un_modele_connu():
    t = np.logspace(-5, 0, 60)
    model = foster.fit(t, zth(t), terms=4)
    assert len(model.r) == 4 and np.all(model.r > 0)
    assert np.allclose(model.r, R, rtol=0.02) and np.allclose(model.tau, TAU, rtol=0.05)
    assert model.rth == pytest.approx(R.sum(), rel=1e-3)
    assert model.max_relative_error < 0.005
    lines = model.text().splitlines()
    assert len(lines) == 4 and len(lines[0].split("\t")) == 2


def test_robuste_au_bruit_de_numerisation():
    t = np.logspace(-5, 0, 60)
    noisy = zth(t) * (1 + 0.01 * np.random.default_rng(1).standard_normal(len(t)))
    model = foster.fit(t, noisy, terms=4)
    assert np.all(model.r >= 0) and model.max_relative_error < 0.03
    assert model.rth == pytest.approx(R.sum(), rel=0.03)
    assert len(foster.fit(t, noisy, terms=2).r) <= 2       # moins de termes demandés


def test_courbe_inutilisable():
    with pytest.raises(foster.FosterError, match="3 points"):
        foster.fit([1e-3, 1e-2], [0.1, 0.2])


def zth_graph():
    """Zth en ms et K/W, log-log : impulsion unique + rapports cycliques 0,5 et 0,2."""
    cal = AxisCalibration((0, 1000), (1000, 1000), (0, 1000), (0, 0), 1e-2, 1e3, 1e-3, 1.0,
                          log_x=True, log_y=True)
    graph = document.Graph("Zth", calibration=cal, x_axis=document.Axis("t", "ms"),
                           y_axis=document.Axis("ZthJC", "K/W"))
    t_ms = np.logspace(-2, 3, 40)
    for name, extra in (("0.5", 0.17), ("D = 0,2", 0.07), ("Single pulse", 0.0)):
        dataset = document.Dataset(name)
        dataset.set_data(np.column_stack((t_ms, zth(t_ms / 1000) + extra)), cal)
        graph.datasets.append(dataset)
    return graph


def test_courbe_a_impulsion_unique():
    graph = zth_graph()
    assert foster.single_pulse(graph).name == "Single pulse"
    graph.datasets[2].name = "Courbe 3"                 # sans nom : la plus basse hors D
    assert foster.single_pulse(graph).name == "Courbe 3"
    graph.datasets = graph.datasets[:2]
    with pytest.raises(foster.FosterError, match="rapport cyclique"):
        foster.single_pulse(graph)
