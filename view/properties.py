# view/properties.py
"""
Arbres de paramètres du panneau de droite. Un Parameter par groupe, pour que le
contrôleur n'écoute que le groupe concerné :
    component   fiche du composant
    graph       grandeurs et unités des axes, calibration
    dataset     courbe sélectionnée
    extraction  couleur, pinceau, algorithme, grille de X
    model       modèle ajusté sur la courbe
"""
import pyqtgraph.parametertree as ptree

from model.extraction import INTERPOLATIONS, METHODS
from model.fit import PRESETS
from model.datasheet import KINDS
from model.groups import GROUPS
from model.plecs import ROLES

# libellé affiché -> rôle enregistré
PLECS_ROLES = {label: key for key, label in ROLES.items()}
# rôle -> libellé des réglages de l'export (sources, loi en Rg)
PLECS_SOURCES = {"turn_on": "fermeture", "turn_off": "ouverture", "conduction": "conduction"}
PLECS_RG = {"turn_on": "fermeture", "turn_off": "ouverture"}
# libellé affiché -> type / groupe enregistré (model.datasheet.KINDS, model.groups.GROUPS)
KIND_LABELS = {label: key for key, label in KINDS.items()}
GROUP_LABELS = {label: key for key, label in GROUPS.items()}

CATEGORIES = ["", "IGBT", "MOSFET", "JFET", "Diode", "Thyristor", "Condensateur", "Inductance",
              "Transformateur", "Dissipateur", "Autre"]


def component() -> ptree.Parameter:
    return ptree.Parameter.create(name="Composant", type="group", children=[
        {"name": "Nom", "type": "str", "value": ""},
        {"name": "Fabricant", "type": "str", "value": ""},
        {"name": "Référence", "type": "str", "value": ""},
        {"name": "Catégorie", "type": "list", "limits": CATEGORIES, "value": ""},
        {"name": "Notes", "type": "text", "value": "", "expanded": False},
        {"name": "Export PLECS", "type": "group", "expanded": False, "children": [
            {"name": "Axe de courant (A)", "type": "str", "value": "",
             "tip": "« 0 10 20 ... » ; vide : axe automatique de 0 au plus fort courant relevé"},
            {"name": "Intervalles (axe auto)", "type": "int", "value": 10, "limits": (1, 200)},
            {"name": "Point (0, 0)", "type": "bool", "value": True,
             "tip": "Énergie et chute de tension nulles à courant nul"},
            {"name": "Ligne 0 V", "type": "bool", "value": True,
             "tip": "Énergie nulle à 0 V : PLECS la fait varier avec la tension"},
            {"name": "Facteur de sécurité Csecu", "type": "bool", "value": False,
             "tip": "Formules E*Csecu et v*Csecu, variable Csecu réglée dans PLECS"},
            {"name": "Sources", "type": "group", "expanded": False,
             "tip": "Tables PLECS tirées des graphiques qui ont le rôle, ou d'une fonction "
                    "tabulée (réseau de courbes)", "children": [
                {"name": f"Source {label}", "type": "list", "limits": {"Graphiques": ""},
                 "value": ""} for label in PLECS_SOURCES.values()] + [
                {"name": "Paramètres imposés", "type": "str", "value": "",
                 "tip": "Variables des fonctions qui ne sont pas des axes PLECS : « VGS = "
                        "18 V » (aussi Tj ou VDS constants)"},
            ]},
            {"name": "Loi en Rg", "type": "group", "expanded": False,
             "tip": "E*lookup('Rgon_table', Rgon, T) : rapport E(Rg)/E(Rg de test) tiré "
                    "d'une fonction E(RG; Tj)", "children": [
                {"name": f"E(RG) {label}", "type": "list", "limits": {"Aucune": ""},
                 "value": ""} for label in PLECS_RG.values()] + [
                {"name": "Rg de test (Ω)", "type": "str", "value": "",
                 "tip": "Vide : lue dans les paramètres des graphiques d'énergie (RG = 2,5 Ω)"},
            ]},
            {"name": "Exposant Kv (tension)", "type": "str", "value": "",
             "tip": "E*(v/Vref)^Kv quand la table n'a qu'une tension ; vide : ligne 0 V "
                    "(énergie proportionnelle à v) ou tensions de la table"},
            {"name": "Modèle thermique Foster", "type": "text", "value": "",
             "tip": "Une ligne « R tau » par élément (K/W, s), collage Excel accepté"},
            {"name": "Termes de Foster", "type": "int", "value": 4, "limits": (1, 12),
             "tip": "Nombre de termes R·(1 − exp(−t/τ)) au plus"},
            {"name": "Ajuster Foster sur la Zth", "type": "action",
             "tip": "Courbe à impulsion unique du graphique d'impédance thermique : τ en "
                    "échelle log, R ≥ 0 (moindres carrés non négatifs) ; remplit le modèle "
                    "thermique et trace le modèle sur la courbe"},
            {"name": "Exporter pour PLECS", "type": "action"},
        ]},
    ])


def graph() -> ptree.Parameter:
    return ptree.Parameter.create(name="Graphique", type="group", children=[
        {"name": "Nom", "type": "str", "value": ""},
        {"name": "Grandeur X", "type": "str", "value": "", "tip": "IC, VDS, f..."},
        {"name": "Unité X", "type": "str", "value": "", "tip": "A, V, kHz... (unités de formules)"},
        {"name": "Grandeur Y", "type": "str", "value": ""},
        {"name": "Unité Y", "type": "str", "value": ""},
        {"name": "Calibration", "type": "str", "value": "non calibré", "readonly": True},
        {"name": "Type", "type": "list", "limits": KIND_LABELS, "value": "other",
         "tip": "Représentation (sortie VDS(ID), RDS(on), énergies...) ; proposée d'après "
                "les axes ou l'import PDF"},
        {"name": "Groupe", "type": "list", "limits": GROUP_LABELS, "value": "other",
         "tip": "Domaine du graphique (dossier de l'arborescence) ; proposé d'après le type. "
                "Aussi : glisser le graphique sur un autre groupe"},
        {"name": "Paramètres", "type": "group", "addText": "Ajouter un paramètre",
         "tip": "Grandeurs dont dépendent les courbes (VGS, Tj...) : valeur commune, ou vide "
                "pour une valeur par courbe", "children": [
            {"name": "Déduire des courbes", "type": "action",
             "tip": "Déclare les paramètres écrits dans les conditions et les noms des "
                    "courbes (« VGS = 10 V »)"},
         ]},
        {"name": "Variables", "type": "str", "value": "", "readonly": True,
         "tip": "Grandeurs du graphique et paramètres des courbes"},
        {"name": "Rôle PLECS", "type": "list", "limits": PLECS_ROLES, "value": ""},
        {"name": "Modifier les valeurs des axes", "type": "action"},
    ])


def graph_parameter(index: int, symbol: str, unit: str, value: str) -> dict:
    """Paramètre déclaré n° index du graphique : symbole, unité, valeur (vide : variable)."""
    return {"name": f"p{index}", "title": symbol or "(sans symbole)", "type": "group",
            "removable": True, "children": [
                {"name": "Symbole", "type": "str", "value": symbol,
                 "tip": "VGS, Tj, VDS... (comparé sans casse ni indices : V_GS = VGS)"},
                {"name": "Unité", "type": "str", "value": unit,
                 "tip": "V, °C, A... (unités de formules)"},
                {"name": "Valeur", "type": "str", "value": value,
                 "tip": "Valeur commune à toutes les courbes ; vide : une valeur par courbe"},
            ]}


def curve_value(key: str, heading: str, value: str) -> dict:
    """Valeur d'un paramètre variable du graphique pour la courbe choisie."""
    return {"name": f"v:{key}", "title": heading, "type": "str", "value": value,
            "tip": "Paramètre variable déclaré par le graphique"}


def dataset() -> ptree.Parameter:
    return ptree.Parameter.create(name="Courbe", type="group", children=[
        {"name": "Nom", "type": "str", "value": ""},
        {"name": "Condition", "type": "str", "value": "",
         "tip": "Note libre (f = 1 MHz...) ; un paramètre non déclaré par le graphique y est "
                "encore lu (« VGS = 10 V »)"},
        {"name": "Couleur", "type": "color", "value": "#d62728"},
        {"name": "Points", "type": "int", "value": 0, "readonly": True},
        {"name": "Trier par X", "type": "action"},
        {"name": "Effacer les points", "type": "action"},
    ])


def extraction() -> ptree.Parameter:
    return ptree.Parameter.create(name="Extraction automatique", type="group", children=[
        {"name": "Couleur de la courbe", "type": "color", "value": "#000000"},
        {"name": "Couleur dominante du masque", "type": "action"},
        {"name": "Tolérance couleur", "type": "float", "value": 120.0, "limits": (1, 442),
         "step": 5, "tip": "Distance RGB admise (0 à 441)"},
        {"name": "Rayon du pinceau", "type": "float", "value": 8.0, "limits": (1, 200),
         "suffix": "px"},
        {"name": "Méthode", "type": "list", "limits": list(METHODS), "value": METHODS[1]},
        {"name": "Fenêtre dx", "type": "float", "value": 5.0, "limits": (1, 500), "suffix": "px"},
        {"name": "Fenêtre dy", "type": "float", "value": 5.0, "limits": (1, 500), "suffix": "px"},
        {"name": "Lissage", "type": "float", "value": 0.0, "limits": (0, 100), "suffix": "px"},
        {"name": "Grille", "type": "group", "children": [
            {"name": "X début", "type": "float", "value": 0.0},
            {"name": "X fin", "type": "float", "value": 1.0},
            {"name": "Pas", "type": "float", "value": 0.1, "limits": (0, None)},
            {"name": "Nombre de points", "type": "int", "value": 0, "limits": (0, 100000),
             "tip": "> 0 : remplace le pas (espacement log sur un axe log)"},
            {"name": "Interpolation", "type": "list", "limits": list(INTERPOLATIONS),
             "value": INTERPOLATIONS[0]},
            {"name": "Extrapoler", "type": "bool", "value": False},
        ]},
        {"name": "Tolérance du squelette", "type": "float", "value": 1.0, "limits": (0, 50),
         "suffix": "px"},
        {"name": "Extraire", "type": "action"},
    ])


def model() -> ptree.Parameter:
    return ptree.Parameter.create(name="Modèle", type="group", children=[
        {"name": "Modèle type", "type": "list", "limits": ["", *PRESETS], "value": ""},
        {"name": "Formule", "type": "str", "value": "a*x + b",
         "tip": "Fonction de x ; les autres noms sont les paramètres ajustés"},
        {"name": "Erreur relative", "type": "bool", "value": False,
         "tip": "Minimise l'écart relatif (courbes sur plusieurs décades)"},
        {"name": "Ajuster", "type": "action"},
        {"name": "Résultat", "type": "text", "value": "", "readonly": True},
        {"name": "Supprimer le modèle", "type": "action"},
    ])
