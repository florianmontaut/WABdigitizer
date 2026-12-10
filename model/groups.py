# model/groups.py
"""
Classement des graphiques d'un composant, préparatoire aux modèles : un **groupe** par
domaine physique (liste fixe, pour que le code des modèles sache ce qu'il y trouve) et un
**type** par graphique (la représentation : sortie VDS(ID), RDS(on), énergies...).

    Conduction            sortie, v(i), diode, transfert, résistance à l'état passant
    Commutation           énergies (temps de commutation : « Autre » tant qu'ils ne sont
                          pas reconnus)
    Grille                capacités, charges
    Thermique et limites  impédance thermique, aire de sécurité
    Autre

Champs `Graph.kind` / `Graph.group` vides = automatiques : type d'après les grandeurs
et unités des axes (datasheet.classify), groupe d'après le type (ou le rôle PLECS) ;
remplis par l'import PDF (type reconnu) ou par l'utilisateur. `summary` résume les variables d'un
graphique : « VDS(ID) · VGS : 6, 7, 8 V · Tj = 25 °C ».
"""
from . import datasheet

GROUPS = {
    "conduction": "Conduction",
    "switching": "Commutation",
    "gate": "Grille",
    "thermal": "Thermique et limites",
    "other": "Autre",
}
KIND_GROUPS = {
    "output": "conduction", "conduction": "conduction", "diode": "conduction",
    "transfer": "conduction", "resistance": "conduction",
    "energy": "switching", "energy_other": "switching",
    "capacitance": "gate", "charge": "gate",
    "zth": "thermal", "soa": "thermal",
    "other": "other",
}
ROLE_GROUPS = {"conduction": "conduction", "turn_on": "switching", "turn_off": "switching"}


def guess_kind(graph) -> str:
    """Type d'après les grandeurs, les unités des axes et le nom du graphique."""
    return datasheet.classify(graph.x_axis.quantity, graph.x_axis.unit,
                              graph.y_axis.quantity, graph.y_axis.unit, graph.name)


def default_group(kind: str, plecs_role: str = "") -> str:
    """Groupe proposé : celui du type, sinon celui du rôle PLECS, sinon « other »."""
    group = KIND_GROUPS.get(kind or "", "other")
    if group == "other" and plecs_role in ROLE_GROUPS:
        return ROLE_GROUPS[plecs_role]
    return group


def kind_of(graph) -> str:
    """Type du graphique : choisi (import, utilisateur), sinon d'après ses axes."""
    return graph.kind if graph.kind in datasheet.KINDS else guess_kind(graph)


def group_of(graph) -> str:
    """Groupe du graphique : choisi, sinon celui de son type (ou de son rôle PLECS)."""
    return graph.group if graph.group in GROUPS else default_group(kind_of(graph),
                                                                   graph.plecs_role)


def graph_title(graph) -> str:
    """« VDS(ID) » : grandeur Y en fonction de la grandeur X."""
    x = datasheet.plain(graph.x_axis.quantity) or "X"
    y = datasheet.plain(graph.y_axis.quantity) or "Y"
    return f"{y}({x})"


def _values(labels) -> str:
    """« VGS = 6 V », « VGS = 7 V » -> « 6, 7 V » (unité commune mise en facteur)."""
    rests = [label.split("=", 1)[1].strip() for label in labels]
    parts = [r.rsplit(" ", 1) for r in rests]
    units = {p[1] for p in parts if len(p) == 2}
    if len(units) == 1 and all(len(p) == 2 for p in parts):
        return ", ".join(p[0] for p in parts) + f" {units.pop()}"
    return ", ".join(rests)


def parameters(graph) -> list:
    """
    Paramètres des courbes : [(symbole, [(valeur SI, texte)])], dans l'ordre de première
    apparition ; un paramètre qui varie d'une courbe à l'autre est une variable du réseau.
    """
    from . import parameters as parameters_          # déclarés, puis conditions et noms
    found = {}
    for dataset in graph.datasets:
        for key, (label, value) in parameters_.of(graph, dataset).items():
            entry = found.setdefault(key, (label.split("=", 1)[0].strip(), {}))
            entry[1].setdefault(round(value, 12), label)
    return [(symbol, sorted(values.items())) for symbol, values in found.values()]


def summary(graph) -> str:
    """« VDS(ID) · VGS : 6, 7, 8 V · Tj = 25 °C » : ce que couvre le graphique."""
    parts = [graph_title(graph)]
    varying = [(s, v) for s, v in parameters(graph) if len(v) > 1]
    fixed = [(s, v) for s, v in parameters(graph) if len(v) == 1]
    parts += [f"{symbol} : {_values([label for _, label in values])}"
              for symbol, values in varying]
    parts += [values[0][1] for _, values in fixed]
    return " · ".join(parts)
