# ressources/app_settings.py
"""
Schéma des options de l'application (voir qtsocle.options_panel) : un onglet par groupe
de premier niveau, « key » est le nom de l'option dans les réglages.
"""


def schema(default_library: str) -> dict:
    return {
        "Général": {
            "type": "group",
            "children": {
                # par défaut dans le dossier de données de l'utilisateur ; à régler vers
                # un dossier partagé pour une librairie commune
                "Répertoire de la librairie": {
                    "type": "file",
                    "fileMode": "Directory",
                    "default": default_library,
                    "key": "library_dir",
                },
            },
        },
        "Numérisation": {
            "type": "group",
            "children": {
                "Rayon du pinceau (px)": {"type": "float", "default": 8.0,
                                          "limits": [1, 200], "key": "brush_radius"},
                "Tolérance couleur par défaut": {"type": "float", "default": 120.0,
                                                 "limits": [1, 442], "key": "tolerance"},
                # axes parallèles aux bords de l'image (presque tous les graphiques) :
                # origine O = X1 = Y1, X2 et Y2 ramenés sur les axes. Décoché : 4 points
                # libres (image tournée, axes ne se croisant pas à l'origine)
                "Repère orthonormé (3 points : O, X2, Y2)": {
                    "type": "bool", "default": True, "key": "orthogonal_axes"},
                # courbes relevées par l'import d'une datasheet PDF ou d'une capture
                # d'oscilloscope : au-delà de ce nombre de points, Douglas-Peucker à
                # 1 pixel (perpendiculaire), sans changement visible à l'écran
                "Décimation automatique à l'import": {
                    "type": "group",
                    "children": {
                        "Active": {"type": "bool", "default": True,
                                   "key": "import_decimate"},
                        "Nombre de points maximal par courbe": {
                            "type": "int", "default": 500, "limits": [10, None],
                            "key": "import_max_points"},
                    },
                },
            },
        },
        "Export": {
            "type": "group",
            "children": {
                "Séparateur CSV": {"type": "list", "limits": [";", ",", "\t"],
                                   "default": ";", "key": "separator"},
                "Séparateur décimal": {"type": "list", "limits": [",", "."],
                                       "default": ",", "key": "decimal"},
            },
        },
    }
