"""Paramètres déclarés des graphiques (model/parameters.py)."""
import json

import numpy as np
import pytest

from model import compare, document, export, groups, parameters, sheet, signals, tables
from model.parameters import Parameter, infer, problems
from test_tables import mosfet


def declared_mosfet():
    """mosfet() sans texte : Tj fixe par graphique, VGS variable, valeurs saisies."""
    component = mosfet()
    for graph in component.graphs[:2]:
        tj = float(graph.name.split()[-1])
        graph.parameters = [Parameter("V_GS", "V"), Parameter("Tvj", "°C", tj)]
        for dataset, vgs in zip(graph.datasets, (12.0, 18.0)):
            dataset.values = {"vgs": vgs}
            dataset.name, dataset.condition = f"Courbe {int(vgs)}", ""
    return component


def test_cle_sans_casse_ni_indices():
    assert Parameter("V_GS").key == Parameter("Vgs").key == Parameter("VGS").key == "vgs"
    assert Parameter("Tvj").key == Parameter("Tj").key == "tj"


def test_declares_avant_le_texte():
    graph = document.Graph("g", parameters=[Parameter("VGS", "V"), Parameter("Tj", "°C", 25.0)])
    dataset = document.Dataset("VGS = 8 V", condition="Tj = 150 °C, IC = 100 mA",
                               values={"vgs": 10.0})
    found = parameters.of(graph, dataset)
    assert found["vgs"] == ("VGS = 10 V", 10.0)
    assert found["tj"] == ("Tj = 25 °C", 25.0)
    assert "ic" not in found                    # graphique déclaré : le texte n'est plus lu
    legacy = parameters.of(document.Graph("h"), dataset)       # jamais déclaré : texte
    assert legacy["ic"][1] == pytest.approx(0.1) and legacy["vgs"][1] == 8.0
    assert parameters.declared(graph, document.Dataset("c")) == [("Tj", "°C", 25.0)]


def test_deduire_des_courbes():
    graph = document.Graph("g")
    for name, condition in (("VGS = 10 V", "Tj = 25 °C, ID = 500 mA"),
                            ("VGS = 8 V", "Tj = 25 °C, ID = 1 A")):
        graph.datasets.append(document.Dataset(name, condition=condition))
    added = infer(graph)
    assert [(p.symbol, p.unit, p.value) for p in added] == [
        ("Tj", "°C", 25.0), ("ID", "mA", None), ("VGS", "V", None)]
    assert graph.datasets[0].values == {"id": 500.0, "vgs": 10.0}
    assert graph.datasets[1].values == {"id": 1000.0, "vgs": 8.0}   # unité de la 1re
    assert infer(graph) == []                                  # déjà déclarés
    assert not problems(graph)
    assert groups.summary(graph).endswith("ID : 500, 1000 mA · VGS : 8, 10 V · Tj = 25 °C")


def test_plage_et_declaration_retiree():
    """« VGS = -5 to 18 V » n'est pas une valeur ; un paramètre retiré ne revient pas."""
    graph = document.Graph("g")
    graph.datasets.append(document.Dataset("Eon", condition="ID = 15 A, VGS = -5 to 18 V, "
                                                            "VDD = 400 V, Tj = −5 … 25 °C, "
                                                            "RG = 8.2 \u2126"))
    assert [(p.symbol, p.unit) for p in infer(graph)] == [("ID", "A"), ("VDD", "V"),
                                                          ("RG", "Ω")]
    assert "vgs" not in parameters.of(graph, graph.datasets[0])
    graph.parameters.clear()                    # tout retiré : rien n'est relu du texte
    assert parameters.of(graph, graph.datasets[0]) == {}
    assert groups.summary(graph) == groups.graph_title(graph)


def test_problemes_signales():
    graph = document.Graph("g", parameters=[Parameter("VGS", "V"), Parameter("V_GS", "V"),
                                            Parameter("Tj", "degrés"), Parameter("")])
    graph.datasets.append(document.Dataset("c"))
    text = " ; ".join(problems(graph))
    assert "« VGS » et « V_GS » désignent le même paramètre" in text
    assert "unité « degrés » non reconnue" in text
    assert "sans symbole" in text and "VGS : valeur manquante pour « c »" in text


def test_fichier_et_ancien_projet():
    component = declared_mosfet()
    data = json.loads(json.dumps(component.to_dict()))
    loaded = document.Component.from_dict(data)
    assert loaded.graphs[0].parameters == component.graphs[0].parameters
    assert loaded.graphs[1].datasets[1].values == {"vgs": 18.0}
    # ancien projet : champs Tj / Tension des courbes -> paramètres déclarés
    old = json.loads(json.dumps(mosfet().to_dict()))
    for d, (t, v) in zip(old["graphs"][0]["datasets"], ((25, 600), (150, None))):
        d.pop("values")
        d["temperature"], d["voltage"] = t, v
        d["condition"] = "VDS = 600 V" if v else ""
    graph = document.Graph.from_dict(old["graphs"][0])
    assert graph.parameters == [Parameter("Tj", "°C"), Parameter("VDS", "V")]
    assert graph.datasets[0].values == {"tj": 25, "vds": 600}
    assert graph.datasets[1].values == {"tj": 150}


def test_fiche_comparaison_et_lecture():
    component = declared_mosfet()
    data = export.component_dict(component)
    first = data["graphs"][0]
    assert first["parameters"][0] == {"symbol": "V_GS", "unit": "V", "value": None}
    assert first["curves"][0]["parameters"] == [
        {"symbol": "V_GS", "unit": "V", "value": 12.0},
        {"symbol": "Tvj", "unit": "°C", "value": 25.0}]
    curves = compare.curves_of(data, "essai")
    assert signals.curve_parameters(curves[0])["vgs"] == ("V_GS = 12 V", 12.0)
    read, _ = sheet.component_from_sheet(data, "essai")
    assert read.graphs[0].parameters == component.graphs[0].parameters
    assert read.graphs[0].datasets[1].values == {"vgs": 18.0}


def test_table_sur_parametres_declares():
    """Sans aucun texte de condition : ID(VDS; VGS; Tj) par les seules déclarations."""
    component = declared_mosfet()
    curves = tables.component_curves(component, ["Sortie 25", "Sortie 175"])
    t = tables.build(curves)
    assert t.title() == "ID(VDS; V_GS; Tvj)"
    assert t(4, 15, 100) == pytest.approx(4 * (7.5 + 5) / 2)
    assert np.isnan(t(4, 20, 25))


def test_libelles_des_courbes():
    graph = document.Graph("g", parameters=[Parameter("VGS", "V"), Parameter("Tj", "°C", 25.0),
                                            Parameter("RG", "Ω")])
    a = document.Dataset("VGS = 10 V", condition="note", values={"vgs": 10.0, "rg": 5.0})
    b = document.Dataset("Courbe 7", values={"vgs": 8.0})
    assert parameters.label_of(graph, a) == "VGS = 10 V · RG = 5 Ω"      # pas de doublon
    assert parameters.label_of(graph, b) == "Courbe 7 · VGS = 8 V · RG = ?"
    assert parameters.incomplete(graph, b) and not parameters.incomplete(graph, a)
    assert parameters.label_of(document.Graph("h"), b) == "Courbe 7"   # rien de déclaré :
    assert parameters.label_of(document.Graph("h"), a) == "VGS = 10 V (note)"  # condition
    # même libellé dans le comparateur
    component = declared_mosfet()
    component.graphs[0].datasets[0].values = {}
    curves = compare.curves_of(export.component_dict(component), "essai")
    assert [c.short_label for c in curves[:2]] == ["Courbe 12 · V_GS = ?", "Courbe 18 · V_GS = 18 V"]
    assert curves[1].label == "IMLT — Courbe 18 · V_GS = 18 V"


def test_valeurs_lues_dans_les_noms():
    """Réseau « -2 V », « -4 V », « VGS= -6 V » : VGS seule variable en V -> valeurs."""
    from model.parameters import bare_values, fill_from_names
    graph = document.Graph("g")
    for name, condition in (("0 V", "Tj = 25 °C"), ("-2 V", "-2 V, Tj = 25 °C"),
                            ("−4 V", "Tj = 25 °C"), ("VGS= -6 V", "Tj = 25 °C"),
                            ("Courbe 5", "Tj = 25 °C")):
        graph.datasets.append(document.Dataset(name, condition=condition))
    infer(graph)
    assert [(p.symbol, p.value) for p in graph.parameters] == [("Tj", 25.0), ("VGS", None)]
    assert [d.values.get("vgs") for d in graph.datasets] == [0.0, -2.0, -4.0, -6.0, None]
    # valeur saisie gardée ; deux variables de même dimension : ambigu, rien
    graph.datasets[1].values["vgs"] = -2.5
    graph.datasets[4].name = "8 V"
    graph.parameters.append(Parameter("VDS", "V"))
    assert fill_from_names(graph) == 0 and graph.datasets[1].values["vgs"] == -2.5
    assert [v for v, _ in bare_values("ID = 3 A, 25 °C, 2 kV, VGS = -5 to 18 V")] \
        == [25.0, 2000.0]
