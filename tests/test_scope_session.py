"""
Séance TektroWizard : index.json + captures (synthétiques, celles de test_scope), lues
dans plusieurs fils, rangées en un projet (un dossier par capture, image partagée).
"""
import json

import numpy as np
import pytest
from PIL import Image

from model import document, scope, scope_session
from test_scope import PANEL, STATE, capture


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.setattr(scope, "read_panel", lambda rgb, top, reader=None: list(PANEL))


def make_session(folder, n=3, broken=()):
    captures = []
    for k in range(1, n + 1):
        name = f"{k:04d}_13h10m{k:02d}.000s.png"
        if k in broken:
            (folder / name).write_bytes(b"pas une image")
        else:
            Image.fromarray(capture()).save(folder / name)
        captures.append({"numero": k, "fichier": name,
                         "date": f"2026-12-15T13:10:{k:02d}.000",
                         "origine": "manuelle" if k == 2 else "declenchement",
                         "oscilloscope": STATE})
    index = {"application": "TektroWizard", "debut": "2026-12-15T13:09:46",
             "appareil": "TEKTRONIX,DPO7054C", "captures": captures}
    (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return folder


def test_index_de_la_seance(tmp_path):
    session = scope_session.read_session(make_session(tmp_path))
    assert session.instrument == "TEKTRONIX,DPO7054C" and len(session.entries) == 3
    first, second, _ = session.entries
    assert (first.number, first.triggered, second.triggered) == (1, True, False)
    assert first.when.second == 1 and first.time_per_div == pytest.approx(2e-4)
    assert first.zoomed is False
    assert session.channels() == {"CH1": ("V_HT", "V"), "CH2": ("", "A")}
    # un fichier de la séance désigne aussi la séance
    assert scope_session.read_session(first.path).folder == tmp_path
    assert not scope_session.is_session(tmp_path / "ailleurs")


def test_pas_une_seance(tmp_path):
    (tmp_path / "index.json").write_text('{"application": "autre"}', encoding="utf-8")
    with pytest.raises(ValueError):
        scope_session.read_session(tmp_path)


def test_captures_lues_dans_l_ordre(tmp_path, panel):
    session = scope_session.read_session(make_session(tmp_path, 4, broken=(3,)))
    seen = []
    read = scope_session.read_captures(session.entries,
                                       lambda n, total, r: seen.append((n, total)))
    assert [r.entry.number for r in read] == [1, 2, 3, 4]
    assert seen == [(1, 4), (2, 4), (3, 4), (4, 4)]
    assert read[2].capture is None and "illisible" in read[2].error
    assert read[0].capture.channels[0].label == "V_HT"


def test_un_projet_pour_la_seance(tmp_path, panel):
    session = scope_session.read_session(make_session(tmp_path, 3, broken=(3,)))
    read = scope_session.read_captures(session.entries)
    component, warnings = scope_session.to_component(session, read,
                                                     labels={"CH2": "I_PH1"})
    assert [g.name for g in component.graphs] == ["0001 V_HT", "0001 I_PH1",
                                                  "0002 V_HT", "0002 I_PH1"]
    assert [g.datasets[0].name for g in component.graphs[:2]] == ["V_HT", "I_PH1"]
    folders = [g.folder for g in component.graphs]
    assert folders[0] == folders[1] != folders[2]
    assert folders[2].startswith("0002 · 13:10:02 · man.")
    assert component.graphs[0].image is component.graphs[1].image   # image partagée
    assert any("0003_" in w for w in warnings) and "[0003]" in component.notes
    assert all(g.calibrated for g in component.graphs)
    # une voie seulement
    only, _ = scope_session.to_component(session, read, choose={"CH1"})
    assert [g.name for g in only.graphs] == ["0001 V_HT", "0002 V_HT"]


def test_images_partagees_ecrites_une_fois(tmp_path, panel):
    session = scope_session.read_session(make_session(tmp_path, 2))
    component, _ = scope_session.to_component(session,
                                              scope_session.read_captures(session.entries))
    data = component.to_dict()
    assert len(data["images"]) == 2
    assert [g.get("image_ref") for g in data["graphs"]] == [0, 0, 1, 1]
    assert all("image" not in g for g in data["graphs"])
    path = tmp_path / "seance.pdig.json"
    document.save(component, path)
    back = document.load(path)
    assert back.graphs[0].image is back.graphs[1].image
    assert back.graphs[1].image is not back.graphs[2].image
    assert np.array_equal(back.graphs[2].image, component.graphs[2].image)
    assert [g.folder for g in back.graphs] == [g.folder for g in component.graphs]
    assert back.graphs[3].datasets[0].pixels == pytest.approx(
        component.graphs[3].datasets[0].pixels)


def test_image_seule_reste_dans_son_graphique():
    component = document.Component()
    component.add_graph(np.zeros((4, 5, 3), np.uint8))
    data = component.to_dict()
    assert "images" not in data and "image" in data["graphs"][0]
    assert "folder" not in data["graphs"][0]


def test_import_de_la_seance_dans_l_application(tmp_path, panel):
    from PyQt6 import QtCore
    from helpers import dispose, make_controller
    folder = tmp_path / "seance"
    folder.mkdir()
    make_session(folder, 3)
    ctrl = make_controller(tmp_path)
    try:
        assert ctrl.import_session(folder, numbers={1, 2}, ask=False)
        assert len(ctrl.component.graphs) == 4 and ctrl.foldered()
        layout = ctrl.tree_layout()
        assert [members for _, members in layout] == [[0, 1], [2, 3]]
        labels = [ctrl.view.tree.model().item(r).text() for r in range(2)]
        assert labels[0].startswith("0001 · 13:10:01 · décl.") and labels[0].endswith("(2)")
        # une voie par graphique : la courbe directement dans le dossier
        from view.group_tree import ROLE
        folder = ctrl.view.tree.model().item(0)
        assert folder.rowCount() == 2 and folder.child(0).rowCount() == 0
        first = folder.child(0)
        assert first.data(ROLE) == (0, 0) and first.text().startswith("0001 V_HT  (")
        first.setCheckState(QtCore.Qt.CheckState.Unchecked)
        assert not ctrl.component.graphs[0].datasets[0].visible
        ctrl.select(2, None)
        assert ctrl.view.tree.model().item(1).child(0).index() == ctrl.view.tree.currentIndex()
        # un graphique glissé sur un autre dossier ne change pas de dossier
        assert not ctrl.move_graph(0, layout[1][0])
        assert not ctrl.import_session(tmp_path / "rien", ask=False)
    finally:
        dispose(ctrl)


def test_fenetre_d_import(tmp_path, panel):
    """Fenêtre construite sans écran : lecture en arrière-plan, choix, puis import."""
    from helpers import dispose, make_controller
    from view.session_import_dialog import (BASE, CHECK, NAME, STATE,
                                            SessionImportDialog)
    from PyQt6 import QtCore
    folder = tmp_path / "seance"
    folder.mkdir()
    session = scope_session.read_session(make_session(folder, 4, broken=(4,)))
    ctrl = make_controller(tmp_path)
    dialog = SessionImportDialog(session, ctrl.view)
    try:
        assert not dialog.ok.isEnabled()                 # pas avant la fin de la lecture
        assert dialog.wait_read()
        assert dialog.ok.isEnabled() and dialog.ok.text() == "Importer 3 capture(s)"
        table = dialog.captures
        assert table.item(0, BASE).text() == "200 µs/div"
        assert [dialog.channels.item(r, 3).text() for r in range(2)] == ["V", "A"]
        assert table.item(3, STATE).text().startswith("non lue")
        assert table.item(3, CHECK).checkState() == QtCore.Qt.CheckState.Unchecked
        dialog.check_triggered()                         # la 2 est manuelle
        assert dialog.numbers() == {1, 3}
        dialog.check_all()
        assert dialog.numbers() == {1, 2, 3}             # la 4, illisible, reste décochée
        dialog.channels.item(1, NAME).setText("I_PH1")
        dialog.channels.item(0, 0).setCheckState(QtCore.Qt.CheckState.Unchecked)
        choice = dialog.choice()
        assert choice["choose"] == {"CH2"} and choice["labels"]["CH2"] == "I_PH1"
        assert [r.entry.number for r in choice["read"]] == [1, 2, 3]
        dialog._show(1)
        assert "0002" in dialog.details.toPlainText()
        dialog.check_none()
        assert not dialog.ok.isEnabled()
        dialog.reject()
        assert ctrl.import_session(folder, ask=False, **choice)
        assert [g.name for g in ctrl.component.graphs] == ["0001 I_PH1", "0002 I_PH1",
                                                           "0003 I_PH1"]
    finally:
        dialog.deleteLater()
        dispose(ctrl)


def test_seance_glissee(tmp_path, panel):
    from helpers import dispose, make_controller
    folder = tmp_path / "seance"
    folder.mkdir()
    make_session(folder, 2)
    ctrl = make_controller(tmp_path)
    try:
        ctrl.open_files([str(folder / "index.json")])   # sans écran : toute la séance
        assert len(ctrl.component.graphs) == 4 and ctrl.foldered()
        assert not ctrl._is_session(tmp_path)
    finally:
        dispose(ctrl)
