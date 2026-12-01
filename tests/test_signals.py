"""Calculs entre signaux (model/signals.py) : désignation, base de temps, fonctions, unités."""
import dataclasses

import numpy as np
import pytest

from model import document
from model.calibration import AxisCalibration
from model.document import Axis, Component, Dataset, Graph
from model.signals import (AUTO, PERIOD, ComputedCurve, Signal, component_signals, evaluate,
                           evaluate_all)

T_END = 1e-5                                       # 10 µs sur 1000 pixels


def calibration():
    """1000 px = 10 µs en X, 1000 px = 100 en Y (vers le haut)."""
    return AxisCalibration((0, 1000), (1000, 1000), (0, 1000), (0, 0), 0, T_END, 0, 100)


def graph(name, unit, t, y, curve=None):
    pixels = np.c_[t / T_END * 1000, 1000 - y * 10]
    g = Graph(name, calibration=calibration(), x_axis=Axis("t", "s"), y_axis=Axis(name, unit))
    g.datasets.append(Dataset(curve or name, pixels=pixels))
    return g


def component():
    """V : rampe 0 -> 100 V (1001 points) ; I : 20 A constant (101 points, plus lent)."""
    c = Component(name="essai")
    t = np.linspace(0, T_END, 1001)
    c.graphs.append(graph("Vce", "V", t, 100 * t / T_END))
    t = np.linspace(0, T_END, 101)
    c.graphs.append(graph("Ic", "A", t, np.full_like(t, 20.0)))
    return c


def run(formula, signals=None, **kw):
    return evaluate(ComputedCurve(formula=formula, **kw), signals or component_signals(component()))


def test_signaux_d_un_composant_et_designation():
    c = component()
    c.graphs.append(graph("Deux", "V", np.linspace(0, T_END, 11), np.ones(11), "a"))
    c.graphs[-1].datasets.append(Dataset("b", pixels=c.graphs[-1].datasets[0].pixels))
    c.graphs.append(Graph("brut"))                                 # sans calibration : ignoré
    s = component_signals(c)
    assert {"Vce", "Ic", "Vce:Vce", "Deux:a", "Deux:b", "a", "b"} <= set(s)
    assert "Deux" not in s and "brut" not in s
    assert s["Vce"].unit == "V" and np.allclose(s["Vce"].y[-1], 100)
    assert run("[vce]").ok                                          # sans casse
    assert run("[Deux:a] + 1", s).ok


def test_puissance_energie_et_unites():
    p = run("[Vce]*[Ic]")
    assert p.ok and p.unit == "W" and np.allclose(p.y[-1], 2000, rtol=1e-3)
    assert len(p.t) == 1001                       # base de temps du signal le plus fin
    assert any("plus lent" in w for w in p.warnings)
    e = run("integ([Vce]*[Ic]; 0; 1e-5)")
    assert e.value == pytest.approx(0.01, rel=1e-3) and e.unit == "J"
    assert run("integ([Vce]*[Ic])").unit == "J"
    d = run("deriv([Vce])")
    assert d.unit == "V/s" and np.allclose(d.y, 1e7, rtol=1e-3)
    assert run("integ([Ic])").unit == "C"                         # A·s nommé
    assert run("integ([Vce])").unit == "V·s"
    assert run("mean([Vce])").value == pytest.approx(50, rel=1e-3)
    assert run("rms([Ic]; 2e-6; 4e-6)").value == pytest.approx(20)
    assert run("pkpk([Vce])").value == pytest.approx(100, rel=1e-3)
    assert run("[Vce]*[Ic]", unit="kW").unit == "kW"             # unité saisie


def test_temps_moyenne_glissante_et_pas_propre():
    r = run("[Ic] * sin(2*pi*1e5*t)")
    assert r.ok and r.y[25] == pytest.approx(20, rel=1e-3)         # t = 2,5 µs
    m = run("movavg([Vce]; 5)")
    assert np.allclose(m.y[2:-2], run("[Vce]").y[2:-2])          # rampe : inchangée
    p = run("[Vce]", base=PERIOD, period=1e-6)
    assert len(p.t) == 11 and np.allclose(p.y, np.arange(11) * 10, atol=1e-6)
    assert not run("[Vce]", base=PERIOD, period=1e-15).ok          # trop de points


def test_signaux_non_synchrones_intervalle_commun():
    s = {"A": Signal("A", np.linspace(0, 10, 11), np.arange(11.0), "V"),
         "B": Signal("B", np.linspace(5, 20, 151), np.ones(151), "V")}
    r = evaluate(ComputedCurve(formula="[A]+[B]"), s)
    assert r.t[0] == 5 and r.t[-1] == 10                          # intervalle commun
    assert np.allclose(r.y, r.t + 1)
    s["C"] = Signal("C", np.array([30.0, 40.0]), np.zeros(2))
    assert "commun" in evaluate(ComputedCurve(formula="[A]+[C]"), s).error


def test_erreurs():
    assert "inconnu" in run("[Vge]").error and "[Vce]" in run("[Vge]").error
    assert run("").error == "formule vide"
    assert "argument" in run("deriv([Vce]; 2)").error
    assert "signal" in run("deriv(3)").error
    assert "entier" in run("movavg([Vce]; 1.5)").error
    assert run("[Vce]*(").error


def test_voies_calculees_en_chaine_et_enregistrees(tmp_path):
    c = component()
    c.computed = [ComputedCurve("P", "[Vce]*[Ic]"), ComputedCurve("E", "integ([P])"),
                  ComputedCurve("Vce", "1")]
    results = evaluate_all(c.computed, component_signals(c))
    assert results[0].unit == "W" and results[1].ok and results[1].unit == "J"
    assert np.allclose(results[1].y[-1], 0.01, rtol=1e-3)
    assert "déjà pris" in results[2].error
    path = tmp_path / "p.pdig.json"
    document.save(c, path)
    back = document.load(path).computed
    assert [(v.name, v.formula, v.base) for v in back] == [
        ("P", "[Vce]*[Ic]", AUTO), ("E", "integ([P])", AUTO), ("Vce", "1", AUTO)]


# ================================================================ courbes de composants
def varistor(reference="S25K420"):
    """Caractéristique V(I) log-log : 1 mA -> 680 V, 100 A -> 1100 V (1000 px par décade)."""
    cal = AxisCalibration((0, 1000), (5000, 1000), (0, 1000), (0, 0), 1e-3, 1e2, 100, 1e4,
                          log_x=True, log_y=True)
    current = np.array([1e-3, 1.0, 100.0])
    voltage = np.array([680.0, 900.0, 1100.0])
    pixels = cal.scaled_to_pixel(np.c_[np.log10(current), np.log10(voltage)])
    g = Graph("VI", calibration=cal, x_axis=Axis("I", "A"), y_axis=Axis("V", "V"))
    g.datasets.append(Dataset("max", pixels=pixels))
    return Component(name="Varistance", part_number=reference, category="Varistor", graphs=[g])


def courant(unit="A", scale=1.0):
    t = np.linspace(0, 1e-3, 5)
    return {"Current": Signal("Current", t, np.array([100, 10, 1, 0.1, 0]) * scale, unit, "s")}


def test_courbe_de_la_librairie_en_fonction(tmp_path):
    from model import library
    from model.signals import CurveTables
    library.publish(varistor(), tmp_path)
    tables = CurveTables(None, tmp_path)
    assert {"S25K420", "S25K420:max", "S25K420:VI", "S25K420:VI:max"} <= set(tables.names())
    r = evaluate(ComputedCurve(formula="curve([S25K420]; [Current])"), courant(), tables)
    assert r.ok and r.unit == "V" and not r.warnings
    # interpolation en log-log : 10 A au milieu (en log) de 1 A et 100 A
    assert r.y[:2] == pytest.approx([1100, np.sqrt(900 * 1100)], rel=1e-6)
    assert np.isnan(r.y[-1])                                  # 0 A : hors de la courbe
    # mA converti en A ; nom sans casse ; nombre -> nombre
    r = evaluate(ComputedCurve(formula="curve([s25k420:max]; [Current])"),
                 courant("mA", 1000), tables)
    assert r.y[0] == pytest.approx(1100) and r.unit == "V"
    assert evaluate(ComputedCurve(formula="curve([S25K420]; 1)"), courant(),
                    tables).value == pytest.approx(900)
    # dimensions différentes : signalé, pas converti
    r = evaluate(ComputedCurve(formula="curve([S25K420]; [Current])"), courant("V"), tables)
    assert r.ok and "non converti" in r.warnings[0]
    # erreurs
    r = evaluate(ComputedCurve(formula="curve([X]; [Current])"), courant(), tables)
    assert "courbe inconnue" in r.error and "[S25K420]" in r.error
    assert "entre crochets" in evaluate(ComputedCurve(formula="curve(1; [Current])"),
                                        courant(), tables).error


def test_courbe_du_composant_ouvert_prioritaire(tmp_path):
    from model import library
    from model.signals import CurveTables
    library.publish(varistor(), tmp_path)
    local = varistor()
    local.graphs[0].datasets[0].pixels[:, 1] -= 100           # autre courbe, même référence
    tables = CurveTables(local, tmp_path)
    mine = evaluate(ComputedCurve(formula="curve([S25K420]; 1)"), courant(), tables).value
    other = evaluate(ComputedCurve(formula="curve([VI:max]; 1)"), courant(), tables).value
    assert mine == other and mine > 900                       # composant ouvert d'abord


def test_courbe_reciproque(tmp_path):
    from model import library
    from model.signals import CurveTables
    library.publish(varistor(), tmp_path)
    tables = CurveTables(None, tmp_path)
    t = np.linspace(0, 1e-3, 4)
    volts = {"Vmov": Signal("Vmov", t, np.array([500, 900, np.sqrt(900 * 1100), 1100]), "kV")}
    volts["Vmov"].y /= 1000                                   # en kV : converti en V
    r = evaluate(ComputedCurve(formula="curve([S25K420]; [Vmov]; inverse)"), volts, tables)
    assert r.ok and r.unit == "A" and not [w for w in r.warnings if "non converti" in w]
    assert np.isnan(r.y[0]) and r.y[1:] == pytest.approx([1, 10, 100], rel=1e-6)
    # aller-retour
    assert evaluate(ComputedCurve(formula="curve([S25K420]; curve([S25K420]; 3); Inverse)"),
                    volts, tables).value == pytest.approx(3)
    # option inconnue ; courbe non monotone
    assert "options possibles" in evaluate(
        ComputedCurve(formula="curve([S25K420]; 1; inverser)"), volts, tables).error
    bump = varistor("BOSSE")
    bump.graphs[0].datasets[0].pixels[1, 1] -= 2000           # point du milieu au-dessus
    library.publish(bump, tmp_path)
    r = evaluate(ComputedCurve(formula="curve([BOSSE]; 900; inverse)"), volts,
                 CurveTables(None, tmp_path))
    assert "monotone" in r.error


def output_characteristic():
    """Vce(Ic) linéaire : 4 courbes, VGE (nom) 15 / 18 V × Tj (condition) 25 / 150 °C."""
    cal = AxisCalibration((0, 1000), (1000, 1000), (0, 1000), (0, 0), 0, 100, 0, 10)
    g = Graph("Sortie", calibration=cal, x_axis=Axis("IC", "A"), y_axis=Axis("VCE", "V"))
    for vge in (15, 18):
        for tj in (25, 150):
            slope = 0.02 * (1 + tj / 100) * 15 / vge            # V/A
            pixels = np.array([[0, 1000], [1000, 1000 - 100 * slope * 100]])
            g.datasets.append(Dataset(f"V_GE = {vge} V", pixels=pixels,
                                      condition=f"Tvj = {tj} °C, IC = 500 mA"))
    return Component(name="IGBT", part_number="IKW40", category="IGBT", graphs=[g])


def test_courbe_choisie_par_ses_parametres(tmp_path):
    from model import library
    from model.signals import CurveTables
    library.publish(output_characteristic(), tmp_path)
    tables = CurveTables(None, tmp_path)

    def value(formula):
        r = evaluate(ComputedCurve(formula=formula), courant(), tables)
        assert r.ok, r.error
        return r.value

    assert value("curve([IKW40]; 50; vge; 15; TJ; 25)") == pytest.approx(0.02 * 1.25 * 50)
    assert value("curve([IKW40:Sortie]; 50; Tj; 150; VGE; 18)") == pytest.approx(
        0.02 * 2.5 * 15 / 18 * 50)
    assert value("curve([IKW40]; 50; Ic; 0.5; VGE; 15; Tj; 25)") > 0   # 500 mA = 0,5 A
    # réciproque d'une courbe choisie
    assert value("curve([IKW40]; 1.25; VGE; 15; Tj; 25; inverse)") == pytest.approx(50)
    # plusieurs courbes : comment préciser
    r = evaluate(ComputedCurve(formula="curve([IKW40]; 50; VGE; 15)"), courant(), tables)
    assert "2 courbes" in r.error and "Tvj = 25 °C | Tvj = 150 °C" in r.error
    r = evaluate(ComputedCurve(formula="curve([IKW40]; 50)"), courant(), tables)
    assert "4 courbes" in r.error and "V_GE = 15 V | V_GE = 18 V" in r.error
    # valeur absente, symbole inconnu, valeur manquante, valeur non constante
    r = evaluate(ComputedCurve(formula="curve([IKW40]; 50; VGE; 12)"), courant(), tables)
    assert "aucune courbe à VGE = 12" in r.error and "V_GE = 18 V" in r.error
    r = evaluate(ComputedCurve(formula="curve([IKW40]; 50; VGS; -5)"), courant(), tables)
    assert "VGS inconnu" in r.error
    r = evaluate(ComputedCurve(formula="curve([IKW40]; 50; VGE)"), courant(), tables)
    assert "valeur manquante" in r.error
    r = evaluate(ComputedCurve(formula="curve([IKW40]; 50; VGE; [Current])"), courant(),
                 tables)
    assert "un nombre est attendu" in r.error


def test_condition_if_avec_une_courbe(tmp_path):
    """Tension de la varistance seulement quand le courant descend (formules 0.2)."""
    from model import library
    from model.signals import CurveTables
    library.publish(varistor(), tmp_path)
    t = np.linspace(0, 4e-3, 5)
    signals = {"Current": Signal("Current", t, np.array([1, 100, 10, 1, 0.1]), "A", "s")}
    r = evaluate(ComputedCurve(formula="if(deriv([Current]) < 0 and [Current] >= 1; "
                                       "curve([S25K420]; [Current]))"),
                 signals, CurveTables(None, tmp_path))
    assert r.ok and r.unit == "V"
    assert np.isnan(r.y[[0, 4]]).all()                        # montée ; sous 1 A
    assert r.y[2:4] == pytest.approx([np.sqrt(900 * 1100), 900])
    r = evaluate(ComputedCurve(formula="if(t > 2e-3; [Current]; 0)"), signals)
    assert r.y.tolist() == [0, 0, 0, 1, 0.1] and r.unit == "A"


def test_interpolation_entre_deux_courbes(tmp_path):
    from model import library
    from model.signals import CurveTables
    library.publish(output_characteristic(), tmp_path)
    tables = CurveTables(None, tmp_path)

    def slope(vge, tj):
        return 0.02 * (1 + tj / 100) * 15 / vge

    def run_(formula):
        r = evaluate(ComputedCurve(formula=formula), courant(), tables)
        assert r.ok, r.error
        return r

    # un paramètre : moyenne des deux courbes à mi-chemin, détail dans les avertissements
    r = run_("curve([IKW40]; 50; VGE; 16.5; Tj; 25)")
    assert r.value == pytest.approx(50 * (slope(15, 25) + slope(18, 25)) / 2)
    assert "interpolée à VGE = 16.5, entre V_GE = 15 V et V_GE = 18 V" in r.warnings[0]
    # deux paramètres : bilinéaire
    r = run_("curve([IKW40]; 50; VGE; 16; Tj; 50)")
    w_v, w_t = 1 / 3, 0.2
    expected = sum(wv * wt * 50 * slope(v, t) for v, wv in ((15, 1 - w_v), (18, w_v))
                   for t, wt in ((25, 1 - w_t), (150, w_t)))
    assert r.value == pytest.approx(expected) and len(r.warnings) == 2   # Tj, VGE
    # réciproque de la courbe interpolée
    v = r.value
    assert run_(f"curve([IKW40]; {v}; VGE; 16; Tj; 50; inverse)").value == pytest.approx(50)
    # pas d'extrapolation
    r = evaluate(ComputedCurve(formula="curve([IKW40]; 50; VGE; 20; Tj; 25)"), courant(),
                 tables)
    assert "pas au-delà" in r.error and "V_GE = 18 V" in r.error


def test_interpolation_sur_un_axe_log():
    from model import compare
    from model.signals import blend
    axis = compare.Axis("I", "A", True)
    a = compare.Curve("c", "", "s", "g", "a", "", axis, axis, np.array([1.0, 100.0]),
                      np.array([1.0, 100.0]))
    b = dataclasses.replace(a, name="b", x=np.array([10.0, 1000.0]), y=np.array([100.0, 1e4]))
    mid = blend(a, b, 0.5, "k = 1")
    assert mid.x.tolist() == [10.0, 100.0]                    # plage commune
    assert mid.y == pytest.approx([10 * np.sqrt(10), 100 * np.sqrt(10)])   # moyenne en log
    assert mid.name == "k = 1 (interpolée)"
