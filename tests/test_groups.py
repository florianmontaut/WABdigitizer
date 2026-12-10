"""Groupes et types des graphiques (model/groups.py)."""
import numpy as np

from model import export, groups
from model.calibration import AxisCalibration
from model.document import Axis, Component, Dataset, Graph


def graph(name="Sortie", x=("VDS", "V"), y=("ID", "A"), names=()):
    cal = AxisCalibration((0, 100), (100, 100), (0, 100), (0, 0), 0, 10, 0, 10)
    g = Graph(name, calibration=cal, x_axis=Axis(*x), y_axis=Axis(*y))
    for n, condition in names:
        g.datasets.append(Dataset(n, condition=condition, pixels=np.array([[0, 100], [50, 50]])))
    return g


def test_type_et_groupe_automatiques_puis_choisis():
    out = graph()
    assert groups.kind_of(out) == "output" and groups.group_of(out) == "conduction"
    assert groups.kind_of(graph(y=("RDS(on)", "Ω"))) == "resistance"
    assert groups.group_of(graph(x=("IC", "A"), y=("E", "mJ"))) == "switching"
    assert groups.group_of(graph(x=("VDS", "V"), y=("C", "pF"))) == "gate"
    assert groups.group_of(graph("Transient thermal impedance", x=("t", "s"),
                                 y=("Zth", "K/W"))) == "thermal"
    assert groups.group_of(graph("Safe operating area")) == "thermal"
    other = graph(x=("f", "Hz"), y=("G", ""))
    assert groups.group_of(other) == "other"
    other.plecs_role = "turn_on"                       # rôle PLECS : commutation
    assert groups.group_of(other) == "switching"
    out.group = "other"                                # choix de l'utilisateur
    assert groups.group_of(out) == "other" and groups.kind_of(out) == "output"
    out.kind = "transfer"
    assert groups.kind_of(out) == "transfer"
    out.group = "inconnu"                              # valeur invalide : automatique
    assert groups.group_of(out) == "conduction"


def test_resume_des_variables():
    g = graph(names=[("VGS = 6 V", "Tj = 25 °C"), ("VGS = 8 V", "Tj = 25 °C"),
                     ("VGS= 10 V", "Tj = 25 °C")])
    assert groups.summary(g) == "ID(VDS) · VGS : 6, 8, 10 V · Tj = 25 °C"
    assert groups.summary(graph(y=("V_DS", "V"), x=("I_D", "A"))) == "VDS(ID)"
    assert [s for s, _ in groups.parameters(g)] == ["Tj", "VGS"]       # ordre d'apparition


def test_projet_et_fiche():
    c = Component(name="essai")
    c.graphs.append(graph())
    c.graphs[0].group, c.graphs[0].kind = "thermal", "soa"
    c.graphs.append(graph(name="v(i)", x=("ID", "A"), y=("VDS", "V")))
    data = Component.from_dict(c.to_dict())
    assert (data.graphs[0].group, data.graphs[0].kind) == ("thermal", "soa")
    assert (data.graphs[1].group, data.graphs[1].kind) == ("", "")   # automatiques
    sheet = export.component_dict(c)
    assert [(g["group"], g["kind"]) for g in sheet["graphs"]] == [
        ("thermal", "soa"), ("conduction", "conduction")]
    from model import sheet as sheets
    shown, _ = sheets.component_from_sheet(sheet)
    assert (shown.graphs[0].group, shown.graphs[0].kind) == ("thermal", "soa")
