# model/plecs.py
"""
Export d'un composant au format de description thermique PLECS (XML
« SemiconductorLibrary » 1.1, espace de noms http://www.plexim.com/xml/semiconductors/).

Chaque graphique a un rôle :
    conduction   chute de tension v(i)        -> <ConductionLoss>, table v[T][i]
    turn_on      énergie à la fermeture E(i)  -> <TurnOnLoss>,     table E[T][V][i]
    turn_off     énergie à l'ouverture E(i)   -> <TurnOffLoss>     (Eoff, ou Err d'une diode)
Chaque courbe porte sa température de jonction (°C) et, pour les énergies, la tension
de commutation (V) : champs de la courbe, sinon lus dans sa condition (« Tj = 125 °C,
VCE = 600 V »).

Tables : toutes les courbes d'un rôle sont rééchantillonnées sur le même axe de courant
(interpolation linéaire, comme PLECS ; prolongement linéaire au-delà des points relevés,
signalé). Options :
    origin         ajoute le point (0, 0) à chaque courbe (énergie / chute nulles à i = 0)
    zero_voltage   ajoute une tension 0 V d'énergie nulle (PLECS interpole alors
                   l'énergie proportionnellement à la tension)
    safety_factor  variable Csecu et formules E*Csecu / v*Csecu (« Table and formula »)

Sources : pour chaque rôle, les graphiques qui l'ont, ou une fonction tabulée
(model.tables, PlecsSettings.sources) ; ses variables qui ne sont pas des axes PLECS
(VGS...) prennent les valeurs imposées (PlecsSettings.imposed, « VGS = 18 V »).

Lois écrites dans la formule (« Table and formula ») :
    Rg         E*lookup('Rgon_table', Rgon, T) : table personnalisée (Table2D) du rapport
               E(Rg)/E(Rg de test) tiré d'une fonction E(RG; Tj), variable Rgon / Rgoff
               (Rgrec pour l'Err d'une diode), valeur par défaut = Rg de test, bornes =
               plage de la table ; lignes de température répétées aux bornes (PLECS
               extrapole linéairement : rapport tenu constant hors des températures).
    tension    E*(max(v,0)/Vref)^Kv quand la table n'a qu'une tension (sans ligne 0 V).
PLECS interpole et extrapole linéairement (tables et lookup).
Les valeurs sont écrites dans l'unité de l'axe Y (mJ...) avec l'attribut scale vers le SI,
le courant est converti en ampères.
"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import numpy as np
from formules import lut, units

NAMESPACE = "http://www.plexim.com/xml/semiconductors/"
VERSION = "1.1"

ROLES = {
    "": "Aucun",
    "conduction": "Conduction : chute de tension v(i)",
    "turn_on": "Fermeture : énergie Eon(i)",
    "turn_off": "Ouverture : énergie Eoff(i) / Err(i)",
}
# rôle -> (élément XML, élément des valeurs, variable de la formule, dimension Y)
ELEMENTS = {
    "turn_on": ("TurnOnLoss", "Energy", "E", "J"),
    "turn_off": ("TurnOffLoss", "Energy", "E", "J"),
    "conduction": ("ConductionLoss", "VoltageDrop", "v", "V"),
}
# catégorie du composant -> classe PLECS
CLASSES = {"IGBT": "IGBT", "MOSFET": "MOSFET", "JFET": "MOSFET", "Diode": "Diode",
           "Thyristor": "Thyristor"}
SAFETY_VARIABLE = "Csecu"
# variable de la résistance de grille dans la formule, par rôle (diode : Err -> Rgrec)
RG_VARIABLES = {"turn_on": ("Rgon", "Turn-on gate resistance [Ohm]"),
                "turn_off": ("Rgoff", "Turn-off gate resistance [Ohm]")}
RG_RECOVERY = ("Rgrec", "Turn-on gate resistance of the switch that imposes di/dt during "
                        "diode recovery [Ohm]")
TEMPERATURE_HOLD = 100.0          # °C : lignes répétées au-delà des températures d'une loi
EXTRAPOLATION_WARNING = 0.05      # prolongement signalé au-delà de 5 % de la plage relevée

_NUMBER = r"(-?\d+(?:[.,]\d+)?)"
_TEMPERATURE = re.compile(r"\bT\w*\s*=\s*" + _NUMBER + r"\s*°?\s*C\b", re.IGNORECASE)
# tension de commutation : VCE, VDS, VCC, VDD, VR, VKA, VDC, Vbus (pas VGE / VGS)
_VOLTAGE = re.compile(r"\bV(?:CE|DS|CC|DD|R|KA|DC|bus|ce|ds|cc|dd|r|ka|dc)\w*\s*=\s*"
                      + _NUMBER + r"\s*(k?)V\b")


class PlecsError(ValueError):
    """Composant incomplet pour PLECS : message affichable tel quel."""


@dataclass
class PlecsSettings:
    current_axis: str = ""          # « 0 10 20 ... » ; vide : axe automatique
    current_points: int = 10        # axe automatique : nombre d'intervalles
    origin: bool = True
    zero_voltage: bool = True
    safety_factor: bool = False
    foster: str = ""                # lignes « R tau » (K/W, s), collées depuis Excel
    sources: dict = field(default_factory=dict)     # rôle -> fonction tabulée ("" : graphiques)
    imposed: str = ""               # « VGS = 18 V » : variables des fonctions hors axes PLECS
    rg_tables: dict = field(default_factory=dict)   # rôle -> fonction E(RG; Tj) ("" : aucune)
    rg_test: str = ""               # Ω ; vide : lue dans les paramètres (RG = 2,5 Ω)
    kv: str = ""                    # exposant de la loi en tension ; vide : axe de tension

    def to_dict(self) -> dict:
        out = dict(vars(self))
        out["sources"], out["rg_tables"] = dict(self.sources), dict(self.rg_tables)
        return out

    @classmethod
    def from_dict(cls, data: dict | None) -> "PlecsSettings":
        known = {k: v for k, v in (data or {}).items() if k in cls.__dataclass_fields__}
        return cls(**known)


# ================================================================ conditions
def _number(text: str) -> float:
    return float(text.replace(",", "."))


def parse_condition(text: str) -> tuple:
    """(température °C, tension V) lues dans « Tj = 125 °C, VCE = 600 V » ; None si absentes."""
    text = text or ""
    match = _TEMPERATURE.search(text)
    temperature = _number(match.group(1)) if match else None
    match = _VOLTAGE.search(text)
    voltage = None
    if match:
        voltage = _number(match.group(1)) * (1000.0 if match.group(2) else 1.0)
    return temperature, voltage


def curve_conditions(graph, dataset) -> tuple:
    """(T, V) de la courbe : paramètres déclarés du graphique, sinon lus dans la condition."""
    from . import parameters
    if parameters.is_declared(graph):
        return parameters.temperature(graph, dataset), parameters.voltage(graph, dataset)
    parsed_t, parsed_v = parse_condition(dataset.condition)
    t = parameters.temperature(graph, dataset)
    v = parameters.voltage(graph, dataset)
    return (t if t is not None else parsed_t), (v if v is not None else parsed_v)


# ================================================================ axes et unités
def _unit_scale(unit_text: str, dimension: str, what: str) -> float:
    """Facteur vers le SI de l'unité d'un axe, après contrôle de sa dimension."""
    try:
        unit = units.parse_unit(unit_text)
    except units.UnitError:
        raise PlecsError(f"{what} : unité « {unit_text} » non reconnue "
                         f"(attendue : {dimension} ou multiple)") from None
    if unit.dims != units.parse_unit(dimension).dims:
        name = units.quantity(units.parse_unit(dimension).dims)
        article = "d'" if name[:1] in "aeéiouy" else "de "
        raise PlecsError(f"{what} : « {unit_text} » n'est pas une unité {article}{name}")
    return unit.scale


def _is_dimension(unit_text: str, dimension: str) -> bool:
    try:
        return units.parse_unit(unit_text).dims == units.parse_unit(dimension).dims
    except units.UnitError:
        return False


def nice_step(span: float, intervals: int) -> float:
    """Pas « rond » (1, 2, 2,5 ou 5 × 10^k) donnant environ intervals intervalles."""
    raw = span / max(1, intervals)
    power = 10.0 ** np.floor(np.log10(raw))
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= factor * power * (1 + 1e-9):
            return factor * power
    return 10.0 * power


def current_axis(settings: PlecsSettings, curves) -> np.ndarray:
    """Axe de courant commun (A), saisi ou automatique de 0 au plus fort courant relevé."""
    if settings.current_axis.strip():
        try:
            values = [lut.parse_number(v) for v in re.split(r"[\s;]+", settings.current_axis.strip())]
        except ValueError as error:
            raise PlecsError(f"axe de courant : « {error} » n'est pas un nombre") from None
        axis = np.array(values)
        if len(axis) < 2 or np.any(np.diff(axis) <= 0):
            raise PlecsError("axe de courant : au moins 2 valeurs strictement croissantes")
        return axis
    i_max = max(curve["i"].max() for curve in curves)
    if i_max <= 0:
        raise PlecsError("courants relevés tous négatifs ou nuls")
    step = nice_step(i_max, settings.current_points)
    return np.arange(0.0, np.ceil(i_max / step - 1e-9) * step + step / 2, step)


def resample(i, y, axis, origin: bool) -> tuple:
    """y(axis) par interpolation linéaire, prolongée linéairement ; (valeurs, prolongement)."""
    order = np.argsort(i, kind="stable")
    i, y = np.asarray(i, float)[order], np.asarray(y, float)[order]
    if origin and i[0] > 0:
        i, y = np.r_[0.0, i], np.r_[0.0, y]
    values = np.interp(axis, i, y)
    low, high = axis < i[0], axis > i[-1]
    if len(i) >= 2:
        values[low] = y[0] + (axis[low] - i[0]) * (y[1] - y[0]) / (i[1] - i[0])
        values[high] = y[-1] + (axis[high] - i[-1]) * (y[-1] - y[-2]) / (i[-1] - i[-2])
    span = i[-1] - i[0]
    beyond = max(0.0, i[0] - axis.min(), axis.max() - i[-1])
    return values, beyond > EXTRAPOLATION_WARNING * span


# ================================================================ courbes d'un rôle
def collect(component, role: str, settings: PlecsSettings | None = None) -> list:
    """
    Courbes des graphiques de ce rôle, ou de la fonction tabulée choisie pour lui
    (settings.sources), en unités SI pour le courant :
    {name, T, V, i (A), y (unité de l'axe Y), y_scale}.
    """
    settings = settings or getattr(component, "plecs", None)
    if settings is not None and settings.sources.get(role):
        return _collect_function(component, role, settings.sources[role], settings)
    element, _, _, dimension = ELEMENTS[role]
    curves = []
    for graph in component.graphs:
        if graph.plecs_role != role:
            continue
        where = f"« {graph.name} »"
        if graph.calibration is None:
            raise PlecsError(f"{where} : graphique non calibré")
        # conduction donnée en i(v) (caractéristique de sortie) : axes échangés
        swap = role == "conduction" and _is_dimension(graph.x_axis.unit, "V") \
            and _is_dimension(graph.y_axis.unit, "A")
        if swap:
            i_scale = _unit_scale(graph.y_axis.unit, "A", f"{where}, axe Y")
            y_scale = _unit_scale(graph.x_axis.unit, dimension, f"{where}, axe X")
        else:
            i_scale = _unit_scale(graph.x_axis.unit, "A", f"{where}, axe X")
            y_scale = _unit_scale(graph.y_axis.unit, dimension, f"{where}, axe Y")
        for dataset in graph.datasets:
            if len(dataset) < 2:
                continue
            name = f"{where} / « {dataset.name} »"
            temperature, voltage = curve_conditions(graph, dataset)
            if temperature is None:
                raise PlecsError(f"{name} : température de jonction inconnue "
                                 "(paramètre Tj du graphique)")
            if role != "conduction" and voltage is None:
                raise PlecsError(f"{name} : tension de commutation inconnue "
                                 "(paramètre VCE, VDS... du graphique)")
            data = dataset.data(graph.calibration)
            data = data[np.isfinite(data).all(axis=1)]
            if swap:
                data = data[:, ::-1]
            if role == "conduction" and np.median(data[:, 0]) < 0:
                data = -data                  # 3e quadrant (diode, courant inverse) : |i|, |v|
            data = data[np.argsort(data[:, 0], kind="stable")]
            curves.append({"name": name, "T": float(temperature),
                           "V": None if voltage is None else float(voltage),
                           "i": data[:, 0] * i_scale, "y": data[:, 1], "y_scale": y_scale})
    return curves


# ================================================================ fonctions tabulées
def _function(component, name: str, what: str):
    """Table (model.tables) de la fonction nommée du composant ; PlecsError sinon."""
    from .tables import TableError
    definition = next((d for d in getattr(component, "tables", []) if d.name == name), None)
    if definition is None:
        raise PlecsError(f"{what} : fonction tabulée « {name} » introuvable")
    try:
        return definition.build(component)
    except TableError as error:
        raise PlecsError(f"{what} : fonction {name} : {error}") from None


def imposed_values(settings: PlecsSettings) -> dict:
    """« VGS = 18 V, Tj = 125 °C » -> {clé: valeur SI}."""
    from .parameters import text_parameters
    return {k: v for k, (_, v) in text_parameters(settings.imposed).items()}


def _celsius(value: float, unit: str) -> float:
    return value - 273.15 if unit.strip() == "K" else value


def _fixed_value(table, imposed: dict, test):
    """Valeur (SI) d'un paramètre constant : imposée, sinon notée dans la table."""
    from .parameters import text_parameters
    noted = {k: v for k, (_, v) in text_parameters(*table.fixed.values()).items()}
    for source in (imposed, noted):
        for key, value in source.items():
            if test(key):
                return value
    return None


def _split_axes(table, role: str, imposed: dict, where: str) -> tuple:
    """
    Rôle de chaque variable de la table : (indice de l'axe des températures ou None,
    indice de l'axe des tensions ou None, {indice: valeur imposée dans l'unité de l'axe}).
    """
    from .parameters import VOLTAGE_SYMBOL, unit_scale
    t_axis = v_axis = None
    fixed = {}
    for k, axis in enumerate(table.axes[1:], 1):
        if axis.key in imposed:
            fixed[k] = imposed[axis.key] / unit_scale(axis.unit)
        elif axis.key == "tj" and t_axis is None:
            t_axis = k
        elif role in ("turn_on", "turn_off") and VOLTAGE_SYMBOL.match(axis.key) \
                and v_axis is None:
            v_axis = k
        else:
            raise PlecsError(f"{where} : {axis.symbol} n'est pas un axe PLECS ; imposer sa "
                             f"valeur (« {axis.symbol} = … » dans Paramètres imposés)")
    return t_axis, v_axis, fixed


def _temperatures(table, t_axis, imposed, where) -> list:
    """[(valeur dans l'unité de l'axe ou None, °C)] : axe Tj, sinon valeur constante."""
    if t_axis is not None:
        axis = table.axes[t_axis]
        return [(float(v), _celsius(float(v), axis.unit)) for v in axis.values]
    value = _fixed_value(table, imposed, lambda k: k == "tj")
    if value is None:
        raise PlecsError(f"{where} : température de jonction inconnue (variable Tj de la "
                         "fonction, ou « Tj = 125 °C » dans Paramètres imposés)")
    return [(None, float(value))]


def _collect_function(component, role: str, name: str, settings: PlecsSettings) -> list:
    """Courbes d'un rôle tirées d'une fonction tabulée : une par (Tj, tension)."""
    from .parameters import VOLTAGE_SYMBOL, unit_scale
    _, _, _, dimension = ELEMENTS[role]
    where = f"{ROLES[role]} : fonction {name}"
    table = _function(component, name, ROLES[role])
    x_axis = table.axes[0]
    i_scale = _unit_scale(x_axis.unit, "A", f"{where}, {x_axis.symbol}")
    y_scale = _unit_scale(table.output.unit, dimension, f"{where}, {table.output.symbol}")
    imposed = imposed_values(settings)
    t_axis, v_axis, fixed = _split_axes(table, role, imposed, where)
    temperatures = _temperatures(table, t_axis, imposed, where)
    if role == "conduction":
        voltages = [(None, None)]
    elif v_axis is not None:
        axis = table.axes[v_axis]
        voltages = [(float(v), float(v) * unit_scale(axis.unit)) for v in axis.values]
    else:
        value = _fixed_value(table, imposed, lambda k: bool(VOLTAGE_SYMBOL.match(k)))
        if value is None:
            raise PlecsError(f"{where} : tension de commutation inconnue (variable VCE, "
                             "VDS... de la fonction, ou « VDS = 400 V » imposée)")
        voltages = [(None, float(value))]
    x = np.asarray(x_axis.values, float)
    curves = []
    for t_value, celsius in temperatures:
        for v_value, volts in voltages:
            args = [x]
            for k in range(1, len(table.axes)):
                args.append(fixed[k] if k in fixed else t_value if k == t_axis else v_value)
            y = np.asarray(table(*args), float)
            keep = np.isfinite(y)
            label = f"{celsius:g} °C" + ("" if volts is None else f", {volts:g} V")
            if keep.sum() < 2:
                raise PlecsError(f"{where} : moins de 2 valeurs à {label} (plage de la "
                                 "fonction, prolongement)")
            curves.append({"name": f"{where} ({label})", "T": celsius, "V": volts,
                           "i": x[keep] * i_scale, "y": y[keep], "y_scale": y_scale})
    return curves


# ================================================================ loi en Rg
def rg_test_value(component, role: str, settings: PlecsSettings) -> float:
    """Résistance de grille de test (Ω) : saisie, sinon lue (RG = 2,5 Ω) dans les
    paramètres des graphiques du rôle, ou dans les constantes de la fonction source."""
    from . import parameters
    if settings.rg_test.strip():
        try:
            return lut.parse_number(settings.rg_test.strip())
        except ValueError:
            raise PlecsError(f"Rg de test : « {settings.rg_test} » n'est pas un "
                             "nombre") from None
    for graph in component.graphs:
        if graph.plecs_role != role:
            continue
        for dataset in graph.datasets:
            for key, (_, value) in parameters.of(graph, dataset).items():
                if key.startswith("rg"):
                    return value
    source = settings.sources.get(role)
    if source:
        found = _fixed_value(_function(component, source, ROLES[role]), {},
                             lambda k: k.startswith("rg"))
        if found is not None:
            return found
    raise PlecsError(f"{ROLES[role]} : résistance de grille de test inconnue (« RG = "
                     "2,5 Ω » dans les paramètres du graphique, ou Rg de test saisie)")


def rg_law(component, role: str, settings: PlecsSettings, device: str):
    """
    Loi en Rg d'un rôle : None sans fonction choisie, sinon {variable, description,
    table (nom), rg (Ω), temperatures (°C), ratios [T][rg], test (Ω)} : rapport
    E(Rg)/E(Rg de test) à chaque température.
    """
    name = settings.rg_tables.get(role)
    if not name:
        return None
    where = f"loi en Rg ({ROLES[role]}) : fonction {name}"
    table = _function(component, name, where)
    x_axis = table.axes[0]
    rg_scale = _unit_scale(x_axis.unit, "Ω", f"{where}, {x_axis.symbol}")
    imposed = imposed_values(settings)
    t_axis, _, fixed = _split_axes(table, "conduction", imposed, where)
    temperatures = _temperatures(table, t_axis, imposed, where)
    test = rg_test_value(component, role, settings)
    x = np.asarray(x_axis.values, float)
    rows = []
    for t_value, celsius in temperatures:
        def args(at):
            out = [at]
            for k in range(1, len(table.axes)):
                out.append(fixed[k] if k in fixed else t_value)
            return out
        y = np.asarray(table(*args(x)), float)
        reference = float(np.atleast_1d(table(*args(np.array([test / rg_scale]))))[0])
        if not np.isfinite(reference) or reference <= 0:
            raise PlecsError(f"{where} : pas de valeur à Rg = {test:g} Ω à {celsius:g} °C "
                             "(Rg de test hors de la fonction)")
        rows.append(y / reference)
    rows = np.array(rows)
    keep = np.isfinite(rows).all(axis=0)
    if keep.sum() < 2:
        raise PlecsError(f"{where} : moins de 2 valeurs de Rg communes à toutes les "
                         "températures (plage, prolongement)")
    variable, description = RG_VARIABLES[role]
    if device == "Diode" and role == "turn_off":
        variable, description = RG_RECOVERY
    return {"variable": variable, "description": description,
            "table": f"{variable}_table", "rg": x[keep] * rg_scale,
            "temperatures": [c for _, c in temperatures], "ratios": rows[:, keep],
            "test": test}


def _custom_table(parent, law):
    """<Table2D> du rapport : lignes de température répétées aux bornes (tenu constant)."""
    temperatures = list(law["temperatures"])
    ratios = list(law["ratios"])
    temperatures = ([temperatures[0] - TEMPERATURE_HOLD] + temperatures
                    + [temperatures[-1] + TEMPERATURE_HOLD])
    ratios = [ratios[0]] + ratios + [ratios[-1]]
    node = ET.SubElement(parent, "Table2D")
    ET.SubElement(node, "Name").text = law["table"]
    ET.SubElement(node, "XAxis").text = _format(law["rg"])
    ET.SubElement(node, "YAxis").text = _format(temperatures)
    values = ET.SubElement(node, "FunctionValues", scale="1")
    for row in ratios:
        ET.SubElement(values, "YDimension").text = _format(np.round(row, 6))


def _kv(settings: PlecsSettings):
    text = settings.kv.strip()
    if not text:
        return None
    try:
        value = lut.parse_number(text)
    except ValueError:
        raise PlecsError(f"exposant Kv : « {text} » n'est pas un nombre") from None
    if value <= 0:
        raise PlecsError("exposant Kv : doit être positif")
    return value


def _common_scale(curves) -> float:
    """Unité d'écriture : celle de la première courbe ; les autres y sont converties."""
    scale = curves[0]["y_scale"]
    for curve in curves:
        curve["y"] = curve["y"] * curve["y_scale"] / scale
    return scale


def _format(values) -> str:
    return " " + " ".join(lut.format_number(round(float(v), 12)) for v in values)


# ================================================================ construction du XML
def _loss_element(parent, role, curves, settings, warnings, factors=()):
    """factors : facteurs de la formule (« lookup('Rgon_table', Rgon, T) »...)."""
    element, values_tag, variable, _ = ELEMENTS[role]
    axis = current_axis(settings, curves)
    scale = _common_scale(curves)
    temperatures = sorted({c["T"] for c in curves})
    factors = list(factors)
    kv = _kv(settings) if role != "conduction" else None
    single = None
    if kv is not None:
        known = sorted({c["V"] for c in curves})
        if len(known) == 1 and known[0] > 0:
            single = known[0]
            factors.append(f"(max(v,0)/{lut.format_number(single)})^{lut.format_number(kv)}")
        else:
            warnings.append(f"{element} : loi en tension Kv ignorée (la table a plusieurs "
                            "tensions : PLECS interpole entre elles)")
    if settings.safety_factor:
        factors.append(SAFETY_VARIABLE)
    node = ET.SubElement(parent, element)
    ET.SubElement(node, "ComputationMethod").text = ("Table and formula" if factors
                                                      else "Table only")
    ET.SubElement(node, "Formula").text = "*".join([variable] + factors)
    ET.SubElement(node, "CurrentAxis").text = _format(axis)

    def row(curve):
        values, extrapolated = resample(curve["i"], curve["y"], axis, settings.origin)
        if extrapolated:
            warnings.append(f"{curve['name']} : prolongée au-delà des points relevés "
                            f"(axe de courant {axis[0]:g} à {axis[-1]:g} A)")
        return values

    if role == "conduction":
        by_temperature = {}
        for curve in curves:
            if curve["T"] in by_temperature:
                raise PlecsError(f"conduction : deux courbes à {curve['T']:g} °C "
                                 f"({by_temperature[curve['T']]['name']}, {curve['name']})")
            by_temperature[curve["T"]] = curve
        ET.SubElement(node, "TemperatureAxis").text = _format(temperatures)
        table = ET.SubElement(node, values_tag, scale=lut.format_number(scale))
        for t in temperatures:
            ET.SubElement(table, "Temperature").text = _format(row(by_temperature[t]))
        return

    voltages = sorted({c["V"] for c in curves})
    if single is not None:          # loi Kv : table constante en tension (0 V = Vref)
        for curve in [c for c in curves if c["V"] == single]:
            curves.append(dict(curve, V=0.0))
        voltages = [0.0, single]
    added_zero = single is None and settings.zero_voltage and 0.0 not in voltages
    if added_zero:
        voltages = [0.0] + voltages
    grid = {}
    for curve in curves:
        key = (curve["T"], curve["V"])
        if key in grid:
            raise PlecsError(f"{element} : deux courbes à {key[0]:g} °C et {key[1]:g} V "
                             f"({grid[key]['name']}, {curve['name']})")
        grid[key] = curve
    missing = [(t, v) for t in temperatures for v in voltages
               if (t, v) not in grid and not (added_zero and v == 0.0)]
    if missing:
        text = ", ".join(f"{t:g} °C / {v:g} V" for t, v in missing)
        raise PlecsError(f"{element} : la table demande une courbe pour chaque couple "
                         f"température / tension ; il manque : {text}")
    ET.SubElement(node, "VoltageAxis").text = _format(voltages)
    ET.SubElement(node, "TemperatureAxis").text = _format(temperatures)
    table = ET.SubElement(node, values_tag, scale=lut.format_number(scale))
    for t in temperatures:
        block = ET.SubElement(table, "Temperature")
        for v in voltages:
            values = np.zeros_like(axis) if (t, v) not in grid else row(grid[(t, v)])
            ET.SubElement(block, "Voltage").text = _format(values)


def foster_elements(text: str) -> list:
    """Lignes « R tau » -> [(R, tau)] ; PlecsError si illisible ou non positif."""
    if not (text or "").strip():
        return []
    try:
        rows = lut.parse_rows(text)
    except ValueError as error:
        raise PlecsError(f"modèle thermique : {error}") from None
    if any(r <= 0 or tau <= 0 for r, tau in rows):
        raise PlecsError("modèle thermique : R et tau doivent être positifs")
    return rows


def build(component, settings: PlecsSettings | None = None) -> tuple:
    """(texte XML, avertissements). PlecsError si le composant ne peut pas être exporté."""
    settings = settings or component.plecs
    device = CLASSES.get(component.category)
    if device is None:
        raise PlecsError(f"catégorie « {component.category or 'aucune'} » : choisir "
                         + ", ".join(CLASSES) + " pour un export PLECS")
    warnings = []
    if component.category == "JFET":
        warnings.append("JFET exporté comme MOSFET (PLECS n'a pas de classe JFET)")
    roles = [role for role in ("turn_on", "turn_off", "conduction")
             if settings.sources.get(role)
             or any(g.plecs_role == role for g in component.graphs)]
    if not roles:
        raise PlecsError("aucun graphique n'a de rôle PLECS (conduction, Eon, Eoff / Err)")

    ET.register_namespace("", NAMESPACE)
    q = f"{{{NAMESPACE}}}"
    root = ET.Element(q + "SemiconductorLibrary", version=VERSION)
    package = ET.SubElement(root, q + "Package", {
        "class": device, "vendor": component.manufacturer,
        "partnumber": component.part_number or component.name})
    laws = {role: rg_law(component, role, settings, device)
            for role in ("turn_on", "turn_off") if role in roles}
    laws = {role: law for role, law in laws.items() if law is not None}
    if settings.safety_factor or laws:
        variables = ET.SubElement(package, q + "Variables")
        if settings.safety_factor:
            variable = ET.SubElement(variables, q + "Variable")
            ET.SubElement(variable, q + "Name").text = SAFETY_VARIABLE
            ET.SubElement(variable, q + "Description").text = "Losses Security Factor"
        for law in laws.values():
            variable = ET.SubElement(variables, q + "Variable")
            ET.SubElement(variable, q + "Name").text = law["variable"]
            ET.SubElement(variable, q + "Description").text = law["description"]
            ET.SubElement(variable, q + "DefaultValue").text = lut.format_number(law["test"])
            ET.SubElement(variable, q + "MinValue").text = lut.format_number(law["rg"][0])
            ET.SubElement(variable, q + "MaxValue").text = lut.format_number(law["rg"][-1])
        if laws:
            custom = ET.SubElement(package, q + "CustomTables")
            for law in laws.values():
                _custom_table(custom, law)
    for role in [r for r, name in settings.rg_tables.items() if name and r not in roles]:
        warnings.append(f"loi en Rg ({ROLES[role]}) : pas de table de ce rôle, ignorée")
    data = ET.SubElement(package, q + "SemiconductorData", type=device)
    for role in roles:
        curves = collect(component, role, settings)
        if not curves:
            raise PlecsError(f"{ROLES[role]} : aucune courbe d'au moins 2 points")
        factors = []
        if role in laws:
            law = laws[role]
            factors.append(f"lookup('{law['table']}', {law['variable']}, T)")
        _loss_element(data, role, curves, settings, warnings, factors)
    for missing in ("turn_on", "turn_off", "conduction"):
        if missing not in roles and not (device == "Diode" and missing == "turn_on"):
            warnings.append(f"pas de graphique « {ROLES[missing]} »")

    thermal = ET.SubElement(package, q + "ThermalModel")
    branch = ET.SubElement(thermal, q + "Branch", type="Foster")
    rows = foster_elements(settings.foster)
    for r, tau in rows:
        ET.SubElement(branch, q + "RTauElement", R=lut.format_number(r),
                      Tau=lut.format_number(tau))
    if not rows:
        warnings.append("modèle thermique vide : à compléter (lignes « R tau »)")
    comment = ET.SubElement(package, q + "Comment")
    lines = (component.notes or "").splitlines() or [""]
    for line in lines:
        ET.SubElement(comment, q + "Line").text = line

    # éléments sans préfixe : sous-éléments créés sans espace de noms -> on le leur donne
    for element in root.iter():
        if not element.tag.startswith("{"):
            element.tag = q + element.tag
    ET.indent(root, space="    ")
    text = ET.tostring(root, encoding="unicode", xml_declaration=False)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + text + "\n", warnings


# ================================================================ relecture
def read_tables(text: str) -> dict:
    """
    Relecture d'un fichier PLECS (tests, vérification) :
    {élément: {"current": [...], "voltage": [...], "temperature": [...], "scale": s,
               "values": tableau [T][V][i] (conduction : [T][i])}}.
    """
    root = ET.fromstring(text.encode("utf-8"))
    q = f"{{{NAMESPACE}}}"

    def floats(node):
        return [float(v) for v in node.text.split()] if node is not None and node.text else []

    out = {"class": root.find(q + "Package").get("class")}
    for element, values_tag, _, _ in ELEMENTS.values():
        node = root.find(f"{q}Package/{q}SemiconductorData/{q}{element}")
        if node is None:
            continue
        table = node.find(q + values_tag)
        if values_tag == "VoltageDrop":
            values = [floats(t) for t in table.findall(q + "Temperature")]
        else:
            values = [[floats(v) for v in t.findall(q + "Voltage")]
                      for t in table.findall(q + "Temperature")]
        out[element] = {"method": node.find(q + "ComputationMethod").text,
                        "formula": node.find(q + "Formula").text,
                        "current": floats(node.find(q + "CurrentAxis")),
                        "voltage": floats(node.find(q + "VoltageAxis")),
                        "temperature": floats(node.find(q + "TemperatureAxis")),
                        "scale": float(table.get("scale")), "values": np.array(values)}
    out["foster"] = [(float(e.get("R")), float(e.get("Tau")))
                     for e in root.iter(q + "RTauElement")]
    out["variables"] = {}
    for node in root.iter(q + "Variable"):
        entry = {tag: node.find(q + tag).text for tag in
                 ("Description", "DefaultValue", "MinValue", "MaxValue")
                 if node.find(q + tag) is not None}
        out["variables"][node.find(q + "Name").text] = entry
    out["custom"] = {}
    for node in root.iter(q + "Table2D"):
        out["custom"][node.find(q + "Name").text] = {
            "x": floats(node.find(q + "XAxis")), "y": floats(node.find(q + "YAxis")),
            "values": np.array([floats(r) for r in node.iter(q + "YDimension")])}
    return out
