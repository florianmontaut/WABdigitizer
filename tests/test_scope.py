"""
Captures d'oscilloscope Tektronix : capture synthétique dans le style de l'écran (cadre
orange, grille 10 × 10 en pointillés, pastilles de zéro, repère de déclenchement, tracés
de couleur, pastilles du panneau). Le texte du panneau est donné tel que lu (la police de
l'écran n'est pas reproduite ici) : le reste de la chaîne est vérifié de bout en bout.
"""
import numpy as np
import pytest

from model import scope

X0, Y0, DX, DY = 16, 3, 100, 52          # grille : bords, division (pixels)
YELLOW, CYAN = (240, 240, 16), (16, 240, 240)
ORANGE = (255, 165, 0)


def disk(img, cx, cy, r, color):
    yy, xx = np.mgrid[:img.shape[0], :img.shape[1]]
    img[(xx - cx) ** 2 + (yy - cy) ** 2 <= r * r] = color


def capture(zero1=420, zero2=470, trigger_div=2):
    """
    Écran 1024 × 736 : CH1 (jaune, 100 V/div) créneau de 0 à 300 V entre 1 et 6 div ;
    CH2 (cyan, 5 V/div) rampe de 0 à 15 V ; t = 0 à trigger_div divisions du bord.
    """
    img = np.zeros((736, 1024, 3), np.uint8)
    img[:, :13] = (84, 104, 168)                      # bande bleue de gauche
    img[0:2, 13:1019] = (208, 112, 16)                # cadre orange
    img[524:526, 13:1019] = (208, 112, 16)
    img[0:526, 13:15] = (208, 112, 16)
    img[0:526, 1017:1019] = (208, 112, 16)
    grid = (49, 46, 40)
    for k in range(11):                               # grille : bords et pointillés
        y = Y0 + k * DY
        x = X0 + k * DX
        if k in (0, 5):
            img[y, X0:X0 + 10 * DX + 1] = grid
        else:
            img[y, X0:X0 + 10 * DX + 1:20] = grid
        img[Y0:Y0 + 10 * DY + 1:10, x] = grid
    img[Y0:Y0 + 10 * DY + 1, X0] = grid               # bords gauche et droit continus
    img[Y0:Y0 + 10 * DY + 1, X0 + 10 * DX] = grid
    # repère de déclenchement ▼
    tx = X0 + trigger_div * DX
    for r in range(8):
        img[Y0 + 1 + r, tx - 7 + r:tx + 8 - r] = ORANGE
    # pastilles de zéro (sur la bande et le cadre)
    disk(img, 7, zero1, 7, YELLOW)
    disk(img, 7, zero2, 7, CYAN)
    # tracés
    xs = np.arange(X0 + 3, X0 + 10 * DX - 2)
    divs = (xs - X0) / DX
    ch1 = np.where((divs > 1) & (divs < 6), 300.0, 0.0)
    ch2 = 15.0 * (divs / 10)
    for values, zero, scale, color in ((ch1, zero1, 100.0, YELLOW), (ch2, zero2, 5.0, CYAN)):
        ys = np.round(zero - values / scale * DY).astype(int)
        for i, (x, y) in enumerate(zip(xs, ys)):
            prev = ys[i - 1] if i else y
            a, b = sorted((prev, y))
            img[a:b + 2, x] = color
    # pastilles du panneau (C1, C2) et d'une mesure (C1 Max)
    for y, color in ((542, YELLOW), (563, CYAN), (663, YELLOW)):
        img[y:y + 10, 31:61] = color
        img[y + 3:y + 7, 40:50] = (0, 0, 0)           # texte sombre de la pastille
    return img


PANEL = [scope.PanelWord("100V/div", (66, 539, 120, 553)),
         scope.PanelWord("5.0v/div", (66, 560, 120, 574)),
         scope.PanelWord("100µs/div", (788, 539, 850, 553)),
         scope.PanelWord("Max", (68, 660, 95, 674)),
         scope.PanelWord("300.0V", (128, 660, 170, 674))]


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.setattr(scope, "read_panel", lambda rgb, top, reader=None: list(PANEL))


def test_quantites_lues():
    assert scope.parse_quantity("200V/div") == (200.0, "V", "/div")
    assert scope.parse_quantity("5.0a/div") == (5.0, "A", "/div")
    value, unit, per = scope.parse_quantity("-38.0µs")
    assert value == pytest.approx(-38e-6) and (unit, per) == ("s", "")
    assert scope.parse_quantity("100MS/s")[1:] == ("S", "/s")
    assert scope.parse_quantity("Auto") is None
    assert scope._standard(1e-5) and scope._standard(4e-4) and not scope._standard(9e-6)


def test_grille_et_reperes():
    img = capture()
    screen = scope.screen_box(img)
    (g,) = scope.find_graticules(img, screen)
    assert (g.x0, g.x1) == (X0, X0 + 10 * DX)
    assert g.y0 == pytest.approx(Y0, abs=1) and g.div_y == pytest.approx(DY, abs=0.3)
    assert scope._trigger_x(img, g) == pytest.approx(X0 + 2 * DX, abs=1.5)
    zeros = scope._zero_badges(scope.channel_masks(img), g, screen)
    assert zeros["CH1"] == pytest.approx(420, abs=1) and zeros["CH2"] == pytest.approx(470, abs=1)


def test_capture_numerisee(panel):
    cap = scope.read_capture(capture())
    assert not cap.zoomed and cap.time_per_div == pytest.approx(1e-4)
    ch1, ch2 = cap.channels
    assert (ch1.name, ch1.scale, ch1.unit) == ("CH1", 100.0, "V")
    assert (ch2.name, ch2.scale, ch2.unit) == ("CH2", 5.0, "V")
    t = cap.times(ch1.pixels[:, 0])
    v = ch1.values(ch1.pixels[:, 1])
    # au zéro, les premiers pixels sont exclus (flèche de la pastille de zéro, même couleur)
    assert t.min() < -1.75e-4 and t.max() == pytest.approx(8e-4, abs=5e-6)
    high = (t > -0.9e-4) & (t < 3.9e-4)                # créneau à 300 V entre 1 et 6 div
    low = (t > 4.1e-4)
    assert np.abs(v[high] - 300).max() < 5 and np.abs(v[low]).max() < 5
    v2 = ch2.values(ch2.pixels[:, 1])
    ramp = 15.0 * (cap.times(ch2.pixels[:, 0]) + 2e-4) / 1e-3
    assert np.abs(v2 - ramp).max() < 0.25              # au pixel près
    assert cap.measurements == [("CH1", "Max", 300.0, "V")]
    assert not ch1.warnings                            # la mesure de la table se retrouve


def test_zero_cache_retrouve_par_la_mesure(panel):
    """Pastille de CH1 cachée sous celle de CH2 : zéro pris sous celle-ci, mesure à l'appui."""
    img = capture(zero1=470, zero2=470)
    img[460:481, 0:15] = 0
    scope_disk = (16, 240, 240)
    disk(img, 7, 470, 7, scope_disk)                   # seule la pastille cyan reste visible
    cap = scope.read_capture(img)
    ch1 = cap.channels[0]
    assert ch1.zero_y == pytest.approx(470, abs=1)
    assert any("zéro caché" in w for w in ch1.warnings)


def test_etiquette_et_curseur_vertical_ignores(panel):
    """Un nom de voie écrit dans la grille et un curseur vertical en pointillés (même
    couleur) ne touchent pas au tracé."""
    img = capture()
    for k in range(4):                                  # « mot » jaune : 4 lettres serrées
        img[150:162, 300 + 5 * k:302 + 5 * k] = YELLOW
        img[150:152, 300 + 5 * k:305 + 5 * k] = YELLOW
    img[Y0 + 2:Y0 + 10 * DY - 1:6, 812] = YELLOW        # curseur vertical en pointillés
    img[Y0 + 3:Y0 + 10 * DY - 1:6, 812] = YELLOW
    img[Y0 + 4:Y0 + 10 * DY - 1:6, 812] = YELLOW
    cap = scope.read_capture(img)
    ch1 = cap.channels[0]
    v = ch1.values(ch1.pixels[:, 1])
    t = cap.times(ch1.pixels[:, 0])
    assert v.max() < 305 and ch1.values(ch1.top).max() < 320   # ni l'étiquette, ni le curseur
    assert np.abs(v[(t > 4.1e-4)]).max() < 5


def test_vue_zoomee_bornes_coherentes():
    g = scope.Graticule(16, 114, 1016, 496)
    cap = scope.ScopeCapture(g, zoomed=True)
    rows = {"CH1": ([], [(1e-5, "s", ""), (-38e-6, "s", ""), (62e-6, "s", "")])}
    scope._zoom_axis(cap, rows)
    assert cap.zoom_window == pytest.approx((-38e-6, 62e-6))
    assert cap.t0_x == pytest.approx(16 + 3.8 * 100)
    # une borne mal lue (« 52.0µs ») : corrigée par la base de temps standard
    cap = scope.ScopeCapture(g, zoomed=True)
    rows = {"CH1": ([], [(1e-5, "s", ""), (-38e-6, "s", ""), (52e-6, "s", "")])}
    scope._zoom_axis(cap, rows)
    assert cap.zoom_window == pytest.approx((-38e-6, 62e-6))
    assert any("incohérents" in w for w in cap.warnings)


def test_pas_d_oscilloscope():
    with pytest.raises(ValueError):
        scope.read_capture(np.full((300, 400, 3), 255, np.uint8))


# ================================================================ DPO7000 et TektroWizard
def test_grille_sans_ligne_centrale():
    """DPO7000 : la ligne centrale cachée par les tracés ; bords haut et bas suffisent."""
    img = capture()
    img[Y0 + 5 * DY, X0 + 1:X0 + 10 * DX] = 0
    img[Y0 + 10 * DY, X0:X0 + 10 * DX + 1] = (49, 46, 40)   # bord bas plein
    (g,) = scope.find_graticules(img, scope.screen_box(img))
    assert (g.x0, g.x1) == (X0, X0 + 10 * DX)
    assert g.y0 == pytest.approx(Y0, abs=1) and g.y1 == pytest.approx(Y0 + 10 * DY, abs=1)


STATE = {   # réglages GPIB (TektroWizard) de la capture synthétique, échelles changées
    "horizontal": {"scale": 2e-4, "position": 20.0, "t_left": -4e-4, "t_right": 1.6e-3},
    "channels": {
        "CH1": {"displayed": True, "scale": 50.0, "zero_div": (Y0 + 5 * DY - 420) / DY, "unit": "V", "label": "V_HT"},
        "CH2": {"displayed": True, "scale": 5.0, "zero_div": (Y0 + 5 * DY - 470) / DY,
                "unit": "A", "label": None},
        "CH3": {"displayed": False, "scale": 1.0, "zero_div": 0.0},
    },
}


def test_reglages_gpib_prioritaires(panel):
    cap = scope.read_capture(capture(), STATE)
    ch1, ch2 = cap.channels                             # CH3 non affichée : écartée
    assert (ch1.scale, ch1.unit, ch1.label) == (50.0, "V", "V_HT")
    assert (ch2.scale, ch2.unit, ch2.label) == (5.0, "A", "")
    g = cap.graticule
    assert ch1.zero_y == pytest.approx(420, abs=0.6)
    assert cap.time_per_div == pytest.approx(2e-4)
    assert cap.times([g.x0, g.x1]) == pytest.approx([-4e-4, 1.6e-3])
    component, _ = scope.to_component(cap, capture())
    assert [gr.name for gr in component.graphs] == ["V_HT", "CH2"]


def test_durees_ecrites():
    assert scope.time_text(5e-3) == "5 ms" and scope.time_text(-38e-6) == "-38 µs"
    assert scope.time_text(0) == "0 s" and scope.time_text(-0.2025) == "-202.5 ms"
    assert scope.time_text(2) == "2 s" and scope.time_text(1e-9) == "1 ns"


def test_zoom_borne_droite_tronquee():
    g = scope.Graticule(16, 144, 1016, 624)
    cap = scope.ScopeCapture(g, zoomed=True)
    rows = {"CH1": ([], [(5e-3, "s", ""), (-202.5e-3, "s", "")])}
    scope._zoom_axis(cap, rows)
    assert cap.zoom_window == pytest.approx((-202.5e-3, -152.5e-3))
    assert any("borne de droite" in w for w in cap.warnings)


def test_zoom_par_les_reglages():
    """Vue zoomée : bornes de « zoom » (TektroWizard) si elles ont été lues."""
    g = scope.Graticule(16, 144, 1016, 624)
    cap = scope.ScopeCapture(g, zoomed=True)
    state = dict(STATE, zoom={"state": "1", "scale": 2.5e-4, "t_left": -26.24e-3,
                              "t_right": -23.74e-3})
    scope._apply_state(cap, {}, state)
    assert cap.time_per_div == pytest.approx(2.5e-4)
    assert cap.zoom_window == pytest.approx((-26.24e-3, -23.74e-3))
    cap = scope.ScopeCapture(g, zoomed=True)
    scope._apply_state(cap, {}, STATE)
    assert cap.time_per_div is None and any("zoomée" in w for w in cap.warnings)


def test_reglages_d_une_seance(tmp_path):
    import json
    index = {"application": "TektroWizard", "captures": [
        {"fichier": "0001_a.png", "oscilloscope": STATE}, {"fichier": "0002_b.png"}]}
    (tmp_path / "index.json").write_text(json.dumps(index), encoding="utf-8")
    assert scope.session_state(tmp_path / "0001_a.png") == json.loads(json.dumps(STATE))
    assert scope.session_state(tmp_path / "0002_b.png") is None
    assert scope.session_state(tmp_path / "autre.png") is None
    assert scope.session_state(tmp_path / "sous" / "0001_a.png") is None


def _dpo_session():
    """Séance réelle du DPO7054C (fichiers de l'utilisateur, non versionnés) : dossier
    donné par TEKTRO_SESSION, sinon tests/captures_DPO/2026-12-15_130946."""
    import os
    import pathlib
    folder = pathlib.Path(os.environ.get("TEKTRO_SESSION") or
                          pathlib.Path(__file__).parent / "captures_DPO" / "2026-12-15_130946")
    if not (folder / "index.json").is_file():
        pytest.skip("séance DPO7054C absente")
    return folder


def test_seance_dpo7054():
    """Les 9 captures : grille trouvée, base de temps lue à l'écran (« ms ») = GPIB."""
    import json
    from PIL import Image
    folder = _dpo_session()
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    for entry in index["captures"]:
        rgb = np.asarray(Image.open(folder / entry["fichier"]).convert("RGB"))
        state = entry["oscilloscope"]
        cap = scope.read_capture(rgb)
        if not cap.zoomed:
            assert cap.time_per_div == pytest.approx(state["horizontal"]["scale"])
        else:
            assert cap.zoom_window is not None
            assert state["horizontal"]["t_left"] <= cap.zoom_window[0] < cap.zoom_window[1] \
                <= state["horizontal"]["t_right"]
        cap = scope.read_capture(rgb, scope.session_state(folder / entry["fichier"]))
        assert [ch.label for ch in cap.channels] == ["V_HT", "V_PH1_N", "I_PH1", "V_CR19"]
        for ch in cap.channels:
            assert ch.ready and len(ch.pixels) > 700
