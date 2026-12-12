"""Fonctions tabulées à plusieurs variables (model/tables.py)."""
import json

import numpy as np
import pytest

from model import tables
from model.calibration import AxisCalibration
from model.compare import Axis, Curve
from model.document import Axis as GraphAxis, Component, Dataset, Graph
from model.tables import BLENDED, EMPTY, EXTENDED, MEASURED, Table, TableError, build

IDS = Axis("IDS", "A", False)
VDS = Axis("VDS", "V", False)


def curve(name, condition, x, y, x_axis=VDS, y_axis=IDS, graph="Sortie"):
    return Curve("IMLT", "MOSFET", "essai", graph, name, condition, x_axis, y_axis,
                 np.asarray(x, float), np.asarray(y, float))


def output(vgs_values=(10, 15, 18), tj_values=(25, 175), top=10.0):
    """ID = g·VDS, g = VGS / 10 · 25 / (Tj / 7 + 21,4...) : linéaire en VDS et en VGS."""
    out = []
    for tj in tj_values:
        for vgs in vgs_values:
            g = vgs / 10 * (1 - (tj - 25) / 300)
            x = np.linspace(0, top, 11)
            out.append(curve(f"VGS = {vgs} V", f"Tj = {tj} °C", x, g * x,
                             graph=f"Sortie {tj} °C"))
    return out


def test_reseau_deux_parametres():
    t = build(output())
    assert t.title() == "IDS(VDS; VGS; Tj)"
    assert t.shape == (50, 3, 2)
    assert [a.symbol for a in t.axes] == ["VDS", "VGS", "Tj"]
    assert t.axes[1].unit == "V" and t.axes[2].unit == "°C"
    assert list(t.axes[2].values) == [25, 175]
    assert np.all(t.origin == MEASURED) and not t.warnings
    # aux nœuds et entre eux (multilinéaire : exact pour une loi bilinéaire en VDS·VGS)
    assert t(5, 15, 25) == pytest.approx(1.5 * 5)
    assert t(5, 12, 25) == pytest.approx(1.2 * 5)
    g175 = 1.5 * (1 - 150 / 300)
    assert t(4, 15, 175) == pytest.approx(g175 * 4)
    assert t.evaluate(4, tj=175, V_GS=15) == pytest.approx(g175 * 4)
    # diffusion numpy, nan hors table
    values = t(np.array([1.0, 2.0]), 15, np.array([[25.0], [175.0]]))
    assert values.shape == (2, 2)
    assert np.isnan(t(5, 20, 25)) and np.isnan(t(11, 15, 25))
    assert "VGS : 10, 15, 18 V" in t.summary()


def test_parametre_constant_et_ordre():
    t = build(output(tj_values=(25,)))
    assert [a.symbol for a in t.axes] == ["VDS", "VGS"]
    assert t.fixed == {"Tj": "Tj = 25 °C"}
    t = build(output(), parameters=["Tj", "VGS"])
    assert [a.symbol for a in t.axes] == ["VDS", "Tj", "VGS"]
    assert t(5, 25, 15) == pytest.approx(7.5)
    with pytest.raises(TableError, match="à garder : VGS"):
        build(output(), parameters=["Tj"])
    with pytest.raises(TableError, match="absentes"):
        build(output(), parameters=["Tj", "VGS", "RG"])


def test_courbes_incompatibles():
    curves = output()
    curves[0] = curve("VGS = 10 V", "Tj = 25 °C", [0, 1], [0, 1], y_axis=Axis("C", "pF", False))
    with pytest.raises(TableError, match="pas comparable"):
        build(curves)
    curves = output()
    curves[1] = curve("courbe", "", [0, 1], [0, 1])             # VGS / Tj inconnus
    with pytest.raises(TableError, match="inconnu"):
        build(curves)
    curves = output()
    curves.append(curves[0])
    with pytest.raises(TableError, match="même combinaison"):
        build(curves)


def test_unites_converties():
    curves = output(tj_values=(25,))
    # une courbe en mA : convertie dans l'unité de la première
    c = curves[1]
    curves[1] = curve(c.name, c.condition, c.x, c.y * 1000, y_axis=Axis("IDS", "mA", False))
    t = build(curves)
    assert t.output.unit == "A"
    assert t(5, 15) == pytest.approx(7.5)


def test_combinaison_manquante_interpolee():
    curves = [c for c in output() if not (c.name == "VGS = 15 V" and "175" in c.condition)]
    t = build(curves)
    assert np.all(t.origin[:, 1, 1] == BLENDED)
    assert any("interpolée" in w for w in t.warnings)
    # VGS = 15 V entre 10 et 18 V, à 175 °C : linéaire en VGS, donc exact ici
    assert t(5, 15, 175) == pytest.approx(1.5 * 0.5 * 5)
    # combinaison au bord : pas de voisine des deux côtés, vide
    curves = [c for c in output() if not (c.name == "VGS = 18 V" and "175" in c.condition)]
    t = build(curves)
    assert np.all(t.origin[:, 2, 1] == EMPTY)
    assert np.isnan(t(5, 18, 175))


def test_plages_differentes_et_prolongement():
    curves = output(tj_values=(25,))
    c = curves[0]                                       # VGS = 10 V relevée jusqu'à 5 V
    curves[0] = curve(c.name, c.condition, c.x[:6], c.y[:6])
    t = build(curves, x_values=np.arange(0, 11))
    assert np.all(t.origin[6:, 0] == EMPTY) and np.all(t.origin[:6, 0] == MEASURED)
    assert np.isnan(t(8, 10)) and t(8, 15) == pytest.approx(12)
    assert any("vide" in w for w in t.warnings)
    t = build(curves, x_values=np.arange(0, 11), extend="linear")
    assert np.all(t.origin[6:, 0] == EXTENDED)
    assert t(8, 10) == pytest.approx(8)
    t = build(curves, x_values=np.arange(0, 11), extend="constant")
    assert t(8, 10) == pytest.approx(5)
    with pytest.raises(TableError):
        build(curves, extend="cubique")


def test_axes_echanges():
    """VDS(IDS ; VGS) depuis IDS(VDS) : partie croissante gardée."""
    curves = output(tj_values=(25,))
    c = curves[0]                                       # palier : saturation
    curves[0] = curve(c.name, c.condition, np.r_[c.x, 12, 14], np.r_[c.y, c.y[-1], c.y[-1]])
    t = build(curves, swap=True, x_values=np.linspace(0, 10, 21))
    assert t.title() == "VDS(IDS; VGS)"
    assert t.output.unit == "V" and t.axes[0].unit == "A"
    assert t(9, 15) == pytest.approx(6)
    assert np.isnan(t(12, 10))                          # au-delà du courant relevé
    assert any("2 point(s) écarté(s)" in w for w in t.warnings)


def test_axes_log():
    """Sortie et X en log : interpolation en log10 (une droite log-log reste exacte)."""
    zth = Axis("Zth", "K/W", True)
    tp = Axis("tp", "s", True)
    curves = []
    for d in (0.1, 0.5):
        x = np.logspace(-5, -1, 9)
        curves.append(curve(f"D = {d}", "", x, (1 + d) * x ** 0.5, x_axis=tp, y_axis=zth))
    t = build(curves, count=9)
    assert t.axes[0].log and t.output.log
    assert t(3e-4, 0.1) == pytest.approx(1.1 * 3e-4 ** 0.5)
    # en paramètre : linéaire sur un axe de paramètre (log de la sortie)
    expected = 10 ** (0.5 * np.log10(1.1 * 1e-3 ** 0.5) + 0.5 * np.log10(1.5 * 1e-3 ** 0.5))
    assert t(1e-3, 0.3) == pytest.approx(expected)


def test_fichier():
    curves = [c for c in output() if not (c.name == "VGS = 18 V" and "175" in c.condition)]
    t = build(curves, count=5)
    text = json.dumps(t.to_dict(), allow_nan=False)    # nan -> null : JSON valide
    back = Table.from_dict(json.loads(text))
    assert back.title() == t.title() and back.fixed == t.fixed
    assert np.array_equal(back.origin, t.origin)
    assert np.allclose(back.values, t.values, equal_nan=True)
    assert back(5, 12, 25) == pytest.approx(t(5, 12, 25))


def mosfet():
    """ID(VDS) linéaires : VGS 12 / 18 V (noms) × Tj 25 / 175 °C (un graphique par Tj)."""
    cal = AxisCalibration((0, 1000), (1000, 1000), (0, 1000), (0, 0), 0, 10, 0, 100)
    component = Component(name="MOS", part_number="IMLT", category="MOSFET")
    for tj in (25, 175):
        g = Graph(f"Sortie {tj}", calibration=cal, x_axis=GraphAxis("VDS", "V"),
                  y_axis=GraphAxis("ID", "A"))
        for vgs in (12, 18):
            gain = vgs / (2 if tj == 25 else 3)          # A/V
            pixels = np.array([[0, 1000], [1000, 1000 - 10 * gain * 10]])
            g.datasets.append(Dataset(f"VGS = {vgs} V", pixels=pixels,
                                      condition=f"Tj = {tj} °C"))
        component.graphs.append(g)
    component.graphs.append(Graph("Autre", calibration=cal, x_axis=GraphAxis("t", "s"),
                                  y_axis=GraphAxis("Zth", "K/W")))
    return component


def test_depuis_un_composant():
    component = mosfet()
    curves = tables.component_curves(component, ["Sortie 25", "Sortie 175"])
    assert len(curves) == 4
    t = build(curves)
    assert t.title() == "ID(VDS; VGS; Tj)"
    assert t(4, 15, 100) == pytest.approx(4 * (7.5 + 5) / 2)


def test_definition_enregistree():
    from model import document
    component = mosfet()
    sortie = component.graphs[0]
    names = [g.name for g in tables.compatible_graphs(component, sortie)]
    assert names == ["Sortie 25", "Sortie 175"]                # pas « Autre » (non calibré)
    definition = tables.TableDef("Rdson", names, swap=True, count=11, x_min=0, x_max=20)
    t = definition.build(component)
    assert t.title() == "VDS(ID; VGS; Tj)" and t.swapped
    assert list(t.axes[0].values) == pytest.approx(np.linspace(0, 20, 11))
    assert t(12, 12, 25) == pytest.approx(2)
    # sources : indices et points dans les unités de la table
    curve = tables.component_curves(component, ["Sortie 175"])[1]
    assert t.locate(curve) == (1, 1)
    x, y = t.points(curve)
    assert x[-1] == pytest.approx(60) and y[-1] == pytest.approx(10)
    component.tables.append(definition)
    back = document.Component.from_dict(json.loads(json.dumps(component.to_dict())))
    assert back.tables == [definition]
    with pytest.raises(TableError, match="introuvable"):
        tables.TableDef("x", ["Absent"]).build(component)
    with pytest.raises(TableError, match="aucun graphique"):
        tables.TableDef("x", []).build(component)
    with pytest.raises(TableError, match="plage de x vide"):
        tables.TableDef("x", names, x_min=5, x_max=5).build(component)


def test_bout_de_courbe_presque_sur_la_grille():
    """ID = 1e-7 A relevé au lieu de 0 : la case 0 A de VDS(ID) n'est pas vide."""
    curves = output(tj_values=(25,))
    curves = [curve(c.name, c.condition, c.x, c.y + 1e-7) for c in curves]
    t = build(curves, swap=True, x_values=np.linspace(0, 10, 11))
    assert np.all(t.origin[0] == MEASURED)
    assert t(0, 15) == pytest.approx(0, abs=1e-6)


def test_prolongement_points_confondus_en_x():
    """Deux points de même x au bout d'une courbe : pente vers le point suivant, sans nan."""
    import warnings
    x = [1.0, 1.0, 2.0, 3.0, 3.0]
    y = [0.0, 1.0, 2.0, 3.0, 5.0]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = tables._extend(np.array(x), np.array(y), np.array([0.0, 4.0]),
                             False, False, "linear")
    assert out[0] == pytest.approx(-2.0)       # pente (2 - 0) / (2 - 1) depuis (1, 0)
    assert out[1] == pytest.approx(8.0)        # pente (5 - 2) / (3 - 2) depuis (3, 5)


# ---------------------------------------------------------------- table() dans les formules
def _formula(formula, component=None, folder=None, **signals_):
    from model import signals
    t = np.linspace(0, 1e-6, 5)
    signals_.setdefault("S", (np.zeros(5), "V"))          # base de temps
    available = {name: signals.Signal(name, t, np.asarray(y, float), unit)
                 for name, (y, unit) in signals_.items()}
    tables_ = signals.CurveTables(component, folder)
    return signals.evaluate(signals.ComputedCurve("M1", formula), available, tables_)


def _with_function():
    component = mosfet()
    component.tables = [tables.TableDef("F1", ["Sortie 25", "Sortie 175"])]
    return component


def test_table_dans_une_formule():
    vds = [0.0, 1.0, 2.0, 3.0, 4.0]
    component = _with_function()
    result = _formula("table([F1]; [VDS]; VGS; 15; Tj; 100)", component, VDS=(vds, "V"))
    assert result.ok, result.error
    assert result.unit == "A"
    assert tables.TableDef("F1", ["Sortie 25", "Sortie 175"]).build(component).usage()         == "table([F1]; VDS; VGS; …; Tj; …)"
    assert np.allclose(result.y, 6.25 * np.array(vds))      # (7,5 + 5) / 2 A/V
    # paramètres en signaux, ordre libre, unités converties (mV -> V), référence
    result = _formula("table([IMLT:F1]; [VDS]; T_j; [Tj]; Vgs; [Vg])", component,
                      VDS=(np.array(vds) * 1000, "mV"), Tj=([25] * 5, "°C"),
                      Vg=([12, 12, 18, 18, 18], "V"))
    assert result.ok, result.error
    assert np.allclose(result.y, [0, 6, 18, 27, 36])
    # nombre seul en SI : VGS = 0,015 kV n'existe pas, 15 V oui
    assert _formula("table([F1]; 2; VGS; 15; Tj; 25)", component).value == pytest.approx(15)


@pytest.mark.parametrize("formula, message", [
    ("table([F1]; 2; VGS; 15)", "valeur de Tj manquante"),
    ("table([F1]; 2; VGS; 15; Tj; 25; RG; 5)", "RG n'est pas une variable"),
    ("table([F1]; 2; VGS; 15; Tj)", "par paires"),
    ("table([F9]; 2; VGS; 15; Tj; 25)", "fonction tabulée inconnue : [F9] (fonctions : [F1]"),
])
def test_table_erreurs(formula, message):
    result = _formula(formula, _with_function())
    assert message in result.error


def test_table_dans_la_fiche_et_la_librairie(tmp_path):
    from model import export, library
    component = _with_function()
    sheet = export.component_dict(component, tables=True)
    assert [t["name"] for t in sheet["tables"]] == ["F1"]
    assert "tables" not in export.component_dict(component)
    component.tables.append(tables.TableDef("F2", ["Inconnu"]))
    _, warnings = library.publish(component, tmp_path)
    assert any("fonction F2" in w for w in warnings)
    result = _formula("table([IMLT:F1]; 2; VGS; 15; Tj; 25)", None, tmp_path)
    assert result.value == pytest.approx(15)
