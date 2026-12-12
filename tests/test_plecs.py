"""Export PLECS : comparaison avec un fichier fait à la main, cas d'erreur."""
import pathlib

import numpy as np
import pytest

from model import document, plecs
from model.calibration import AxisCalibration
from model.plecs import PlecsError, PlecsSettings

REFERENCE = pathlib.Path(__file__).parent / "plecs_reference_PMF75-120.xml"

# courbes du fichier de référence (MOSFET Mitsubishi PMF75-120, Tj = 125 °C, 600 V)
CURRENT = [10, 20, 30, 40, 50, 60, 70, 80]
EON = [0.63, 0.89, 1.14, 1.39, 1.66, 1.89, 2.14, 2.4]          # mJ
EOFF = [0.28, 0.41, 0.55, 0.69, 0.86, 1.08, 1.41, 1.73]        # mJ
VDROP = ([20, 40, 60, 80], [0.62, 1.31, 2.08, 2.9])            # V


def calibration(x_max=100.0, y_max=10.0):
    return AxisCalibration(px_x1=(0, 1000), px_x2=(1000, 1000), px_y1=(0, 1000),
                           px_y2=(0, 0), x1=0, x2=x_max, y1=0, y2=y_max)


def add_graph(component, name, role, x_unit, y_unit, curves, y_max=10.0):
    graph = component.add_graph(np.full((10, 10, 3), 255, np.uint8), name)
    graph.set_calibration(calibration(y_max=y_max))
    graph.plecs_role = role
    graph.x_axis = document.Axis("ID", x_unit)
    graph.y_axis = document.Axis(name, y_unit)
    graph.datasets.clear()
    for condition, xs, ys in curves:
        dataset = graph.add_dataset()
        dataset.condition = condition
        dataset.set_data(np.column_stack((xs, ys)), graph.calibration)
    return graph


def reference_component():
    component = document.Component(name="PMF75-120", manufacturer="Mitsubishi",
                                   part_number="PMF75-120-S002_Mosfet", category="MOSFET")
    add_graph(component, "Eon", "turn_on", "A", "mJ", [("Tj = 125 °C, VDS = 600 V", CURRENT, EON)])
    add_graph(component, "Eoff", "turn_off", "A", "mJ", [("Tj = 125 °C, VDS = 600 V", CURRENT, EOFF)])
    add_graph(component, "VDS(ID)", "conduction", "A", "V", [("Tj = 125 °C", *VDROP)])
    component.plecs = PlecsSettings(current_points=8, safety_factor=True, foster="0,41\t0,1")
    return component


# ---------------------------------------------------------------- conditions
@pytest.mark.parametrize("text, expected", [
    ("Tj = 125 °C, VCE = 600 V", (125.0, 600.0)),
    ("Tvj=25°C ; VGE = 15 V ; VCC = 1,2 kV", (25.0, 1200.0)),
    ("T = -40 °C", (-40.0, None)),
    ("VGS = 15 V", (None, None)),
    ("", (None, None)),
])
def test_conditions_lues_dans_le_texte(text, expected):
    assert plecs.parse_condition(text) == expected


def test_parametres_declares_prioritaires_sur_la_condition():
    from model.parameters import Parameter
    graph = document.Graph("g", parameters=[Parameter("Tvj", "°C", 150.0),
                                            Parameter("V_DS", "kV")])
    dataset = document.Dataset("c", condition="Tj = 25 °C, VCE = 600 V", values={"vds": 0.8})
    assert plecs.curve_conditions(graph, dataset) == (150.0, 800.0)
    assert plecs.curve_conditions(document.Graph("h"), dataset) == (25.0, 600.0)


def test_pas_rond():
    assert plecs.nice_step(80, 8) == 10
    assert plecs.nice_step(450, 10) == 50
    assert plecs.nice_step(37, 10) == 5


# ---------------------------------------------------------------- fichier de référence
def test_reproduit_le_fichier_fait_a_la_main():
    text, warnings = plecs.build(reference_component())
    ours, ref = plecs.read_tables(text), plecs.read_tables(REFERENCE.read_text(encoding="utf-8"))
    assert ours["class"] == ref["class"] == "MOSFET"
    assert ours["foster"] == ref["foster"] == [(0.41, 0.1)]

    for element, rows in (("TurnOnLoss", EON), ("TurnOffLoss", EOFF)):
        mine, theirs = ours[element], ref[element]
        assert (mine["method"], mine["formula"]) == (theirs["method"], theirs["formula"])
        assert mine["scale"] == theirs["scale"] == 0.001
        assert mine["temperature"] == theirs["temperature"] == [125.0]
        assert mine["current"] == [0, 10, 20, 30, 40, 50, 60, 70, 80]
        assert mine["voltage"] == [0.0, 600.0]
        assert np.allclose(mine["values"][0][0], 0)                    # 0 V
        assert np.allclose(mine["values"][0][1][1:], rows)             # 600 V, 10..80 A
        # mêmes valeurs que la référence aux mêmes courants
        ref_600 = theirs["values"][0][theirs["voltage"].index(600.0)]
        assert np.allclose(mine["values"][0][1][1:], np.array(ref_600)[3:])

    mine, theirs = ours["ConductionLoss"], ref["ConductionLoss"]
    assert mine["formula"] == theirs["formula"] == "v*Csecu"
    at = [mine["current"].index(i) for i in theirs["current"]]
    assert np.allclose(mine["values"][0][at], theirs["values"][0])
    assert warnings == []


def test_structure_du_fichier():
    text, _ = plecs.build(reference_component())
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<SemiconductorLibrary '
                           'xmlns="http://www.plexim.com/xml/semiconductors/" version="1.1">')
    assert '<Package class="MOSFET" vendor="Mitsubishi" partnumber="PMF75-120-S002_Mosfet">' in text
    assert "<Name>Csecu</Name>" in text and "ns0:" not in text
    order = [text.index(tag) for tag in ("<Variables>", "<TurnOnLoss>", "<TurnOffLoss>",
                                         "<ConductionLoss>", "<ThermalModel>", "<Comment>")]
    assert order == sorted(order)


# ---------------------------------------------------------------- tables à plusieurs dimensions
def test_plusieurs_temperatures_et_tensions_unites_mixtes():
    component = document.Component(part_number="X", category="IGBT")
    add_graph(component, "Eon 25", "turn_on", "A", "mJ", [
        ("Tj = 25 °C, VCE = 300 V", [10, 100], [0.5, 5.0]),
        ("Tj = 25 °C, VCE = 600 V", [10, 100], [1.0, 10.0])])
    add_graph(component, "Eon 150", "turn_on", "A", "µJ", [
        ("Tj = 150 °C, VCE = 300 V", [10, 100], [800, 8000]),
        ("Tj = 150 °C, VCE = 600 V", [10, 100], [1600, 16000])], y_max=20000)
    component.plecs = PlecsSettings(current_axis="0 50 100", zero_voltage=False)
    tables = plecs.read_tables(plecs.build(component)[0])["TurnOnLoss"]
    assert tables["voltage"] == [300, 600] and tables["temperature"] == [25, 150]
    assert tables["method"] == "Table only" and tables["formula"] == "E"
    assert tables["scale"] == 0.001                            # unité de la 1re courbe : mJ
    assert np.allclose(tables["values"][1][1], [0, 8, 16])     # 150 °C, 600 V, en mJ


def test_prolongement_signale():
    component = reference_component()
    component.plecs.current_axis = "0 50 100 150"
    _, warnings = plecs.build(component)
    assert any("prolongée" in w for w in warnings)


def test_diode_sans_fermeture_ni_modele_thermique():
    component = document.Component(part_number="D", category="Diode")
    add_graph(component, "Err", "turn_off", "A", "mJ", [("Tj = 125 °C, VR = 600 V", CURRENT, EOFF)])
    add_graph(component, "VF", "conduction", "A", "V", [("Tj = 125 °C", *VDROP)])
    text, warnings = plecs.build(component)
    assert "TurnOnLoss" not in text
    assert warnings == ["modèle thermique vide : à compléter (lignes « R tau »)"]


# ---------------------------------------------------------------- erreurs
def test_erreurs_explicites():
    component = reference_component()
    component.category = ""
    with pytest.raises(PlecsError, match="catégorie"):
        plecs.build(component)

    component = reference_component()
    component.graphs[0].datasets[0].condition = "VDS = 600 V"
    with pytest.raises(PlecsError, match="température de jonction inconnue"):
        plecs.build(component)

    component = reference_component()
    component.graphs[0].y_axis.unit = "V"
    with pytest.raises(PlecsError, match="n'est pas une unité d'énergie"):
        plecs.build(component)

    component = reference_component()
    component.graphs[0].y_axis.unit = "bidule"
    with pytest.raises(PlecsError, match="non reconnue"):
        plecs.build(component)

    component = reference_component()      # 25 °C à 600 V seulement : 25 °C / 300 V manque
    graph = component.graphs[0]
    extra = graph.add_dataset()
    extra.condition = "Tj = 25 °C, VDS = 600 V"
    extra.set_data([(10, 0.5), (80, 2.0)], graph.calibration)
    other = graph.add_dataset()
    other.condition = "Tj = 125 °C, VDS = 300 V"
    other.set_data([(10, 0.3), (80, 1.2)], graph.calibration)
    with pytest.raises(PlecsError, match="il manque : 25 °C / 300 V"):
        plecs.build(component)

    component = reference_component()
    component.plecs.foster = "0.4 -1"
    with pytest.raises(PlecsError, match="positifs"):
        plecs.build(component)


def test_reglages_enregistres_dans_le_projet(tmp_path):
    component = reference_component()
    from model.parameters import Parameter
    component.graphs[0].parameters.append(Parameter("VCE", "V"))
    component.graphs[0].datasets[0].values["vce"] = 650.0
    path = tmp_path / "p.pdig.json"
    document.save(component, path)
    loaded = document.load(path)
    assert loaded.plecs == component.plecs
    assert loaded.graphs[2].plecs_role == "conduction"
    assert loaded.graphs[0].parameters == component.graphs[0].parameters
    assert loaded.graphs[0].datasets[0].values["vce"] == 650.0


# ---------------------------------------------------------------- étape 4 : fonctions et lois
def test_conduction_depuis_une_fonction_tabulee():
    """VDS(ID; VGS; Tj) (sortie échangée), VGS imposé : table PLECS v[T][i]."""
    from model import tables
    from test_tables import mosfet
    component = mosfet()
    component.tables = [tables.TableDef("F2", ["Sortie 25", "Sortie 175"], swap=True)]
    component.plecs = PlecsSettings(current_axis="0 30 60", sources={"conduction": "F2"},
                                    origin=False)
    with pytest.raises(PlecsError, match="VGS n'est pas un axe PLECS"):
        plecs.build(component)
    component.plecs.imposed = "VGS = 18 V"
    text, warnings = plecs.build(component)
    table = plecs.read_tables(text)["ConductionLoss"]
    assert table["temperature"] == [25, 175] and table["current"] == [0, 30, 60]
    # 18 V : 9 A/V à 25 °C, 6 A/V à 175 °C
    assert np.allclose(table["values"], [[0, 30 / 9, 60 / 9], [0, 5, 10]], atol=1e-6)
    # valeur entre deux courbes : VDS interpolé entre 12 V (30/6) et 18 V (30/9)
    component.plecs.imposed = "VGS = 15 V"
    table = plecs.read_tables(plecs.build(component)[0])["ConductionLoss"]
    assert np.allclose(table["values"][0], [0, (5 + 30 / 9) / 2, (10 + 60 / 9) / 2], atol=1e-6)


def rg_component():
    """Eon(ID) à 125 / 150 °C (RG = 2,5 Ω, VDS = 600 V) et Eon(RG) aux mêmes Tj."""
    from model import tables
    from model.parameters import Parameter
    component = reference_component()
    component.graphs = component.graphs[:1]
    eon = component.graphs[0]
    eon.parameters = [Parameter("Tj", "°C"), Parameter("RG", "Ω", 2.5),
                      Parameter("VDS", "V", 600.0)]
    eon.datasets[0].condition = ""
    eon.datasets[0].values = {"tj": 125.0}
    hot = eon.add_dataset()
    hot.set_data(np.column_stack((CURRENT, np.array(EON) * 1.2)), eon.calibration)
    hot.values = {"tj": 150.0}
    graph = component.add_graph(np.full((10, 10, 3), 255, np.uint8), "Eon(RG)")
    graph.set_calibration(calibration(x_max=20.0))
    graph.x_axis, graph.y_axis = document.Axis("RG", "Ω"), document.Axis("Eon", "mJ")
    graph.parameters = [Parameter("Tj", "°C")]
    graph.datasets.clear()
    rg = np.array([1.0, 2.5, 5.0, 10.0, 20.0])
    for tj, (a, b) in ((125.0, (1.0, 0.2)), (150.0, (1.2, 0.3))):
        dataset = graph.add_dataset()
        dataset.set_data(np.column_stack((rg, a + b * rg)), graph.calibration)
        dataset.values = {"tj": tj}
    component.tables = [tables.TableDef("ERG", ["Eon(RG)"], count=5)]
    component.plecs = PlecsSettings(current_points=8, rg_tables={"turn_on": "ERG"})
    return component


def test_loi_en_rg():
    component = rg_component()
    text, _ = plecs.build(component)
    read = plecs.read_tables(text)
    assert read["TurnOnLoss"]["formula"] == "E*lookup('Rgon_table', Rgon, T)"
    assert read["TurnOnLoss"]["method"] == "Table and formula"
    assert read["variables"]["Rgon"]["DefaultValue"] == "2.5"
    assert (read["variables"]["Rgon"]["MinValue"], read["variables"]["Rgon"]["MaxValue"]) \
        == ("1", "20")
    custom = read["custom"]["Rgon_table"]
    assert custom["y"] == [25, 125, 150, 250]              # bornes tenues : lignes répétées
    assert custom["x"] == [1, 5.75, 10.5, 15.25, 20]
    expected_125 = (1.0 + 0.2 * np.array(custom["x"])) / (1.0 + 0.2 * 2.5)
    assert np.allclose(custom["values"][1], expected_125, atol=1e-5)
    assert np.allclose(custom["values"][0], custom["values"][1])
    assert np.allclose(custom["values"][-1], custom["values"][2])
    # Rg de test absente : erreur ; saisie : prise telle quelle
    component.graphs[0].parameters[1].value = None
    component.graphs[0].datasets[0].values["rg"] = 2.5        # variable : lue quand même
    assert plecs.rg_test_value(component, "turn_on", component.plecs) == 2.5
    component.graphs[0].parameters.pop(1)
    with pytest.raises(PlecsError, match="résistance de grille de test inconnue"):
        plecs.build(component)
    component.plecs.rg_test = "5"
    read = plecs.read_tables(plecs.build(component)[0])
    assert read["variables"]["Rgon"]["DefaultValue"] == "5"
    # diode : Err -> Rgrec
    component.category = "Diode"
    component.graphs[0].plecs_role = "turn_off"
    component.plecs.rg_tables = {"turn_off": "ERG"}
    read = plecs.read_tables(plecs.build(component)[0])
    assert read["TurnOffLoss"]["formula"] == "E*lookup('Rgrec_table', Rgrec, T)"


def test_loi_en_tension_et_securite():
    component = reference_component()
    component.plecs.kv = "1,3"
    read = plecs.read_tables(plecs.build(component)[0])
    on = read["TurnOnLoss"]
    assert on["formula"] == "E*(max(v,0)/600)^1.3*Csecu"
    assert on["voltage"] == [0, 600]
    assert np.allclose(on["values"][0][0], on["values"][0][1])   # constante en tension
    assert read["ConductionLoss"]["formula"] == "v*Csecu"          # pas de Kv
    component.plecs.kv = "-1"
    with pytest.raises(PlecsError, match="positif"):
        plecs.build(component)


def test_reglages_etape_4_enregistres(tmp_path):
    component = rg_component()
    component.plecs.imposed, component.plecs.kv = "VGS = 18 V", "1.2"
    path = tmp_path / "p.pdig.json"
    document.save(component, path)
    loaded = document.load(path)
    assert loaded.plecs == component.plecs
