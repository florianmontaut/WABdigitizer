# model/tables.py
"""
Fonctions tabulées à plusieurs variables construites depuis un réseau de courbes
(comme les « lookup tables » de PLECS) : y = f(x, p1, p2...).

    ID(VDS ; VGS ; Tj)   caractéristiques de sortie (Diagrams 5 et 6 d'une datasheet :
                         un réseau en VGS à 25 °C, le même à 175 °C)

x est l'abscisse commune des courbes ; les paramètres sont ceux qui varient d'une courbe
à l'autre, lus dans leurs conditions et leurs noms (signals.curve_parameters :
« VGS = 15 V, Tj = 25 °C »). Les paramètres constants (même valeur partout) ne sont pas
des variables : ils restent dans Table.fixed.

Construction (build) :
    - courbes de mêmes dimensions physiques (compare.Frame : unités de la première) ;
    - axes échangés au besoin (swap : VDS(ID) depuis ID(VDS), partie croissante gardée) ;
    - chaque courbe rééchantillonnée sur la grille de x (linéaire, en log sur un axe log),
      nan hors des points relevés ;
    - combinaison de paramètres sans courbe : interpolée entre ses voisines le long d'un
      axe de paramètre (comme signals.blend), sinon vide ;
    - prolongement au-delà des points relevés (extend) : aucun, linéaire, constant.
Chaque case garde son origine (ORIGINS) : relevée, interpolée entre courbes, prolongée,
vide. Évaluation multilinéaire (scipy RegularGridInterpolator), dans l'espace des axes
(log10 sur un axe log) ; nan hors de la table ou près d'une case vide.
"""
import dataclasses
from dataclasses import dataclass, field

import numpy as np
from formules import units

from . import compare, export
from .signals import curve_parameters, parameter_key

TABLE_FORMAT = "ParamDigitizer table v1"
EXTENDS = {"none": "Aucun (cases vides)", "linear": "Linéaire (pente des derniers points)",
           "constant": "Constant (dernière valeur)"}
# origine d'une case
MEASURED, BLENDED, EXTENDED, EMPTY = 0, 1, 2, 3
ORIGINS = {MEASURED: "relevée", BLENDED: "interpolée entre courbes",
           EXTENDED: "prolongée", EMPTY: "vide"}
DEFAULT_COUNT = 50


class TableError(ValueError):
    """Table impossible à construire (courbes incompatibles, paramètre manquant...)."""


@dataclass
class TableAxis:
    symbol: str                 # « VDS », « VGS », « Tj »
    unit: str                   # unité d'écriture des valeurs
    values: np.ndarray          # croissantes
    log: bool = False

    @property
    def key(self) -> str:
        return parameter_key(self.symbol)

    def label(self) -> str:
        return f"{self.symbol} ({self.unit})" if self.unit else self.symbol

    def to_dict(self) -> dict:
        return {"symbol": self.symbol, "unit": self.unit, "log": self.log,
                "values": [float(v) for v in self.values]}

    @classmethod
    def from_dict(cls, data: dict) -> "TableAxis":
        return cls(data.get("symbol", ""), data.get("unit", ""),
                   np.asarray(data.get("values", []), dtype=float), bool(data.get("log")))


@dataclass
class Table:
    """y = f(axes[0], axes[1]...) ; values et origin de forme (len(axe 0), len(axe 1)...)."""
    name: str
    output: TableAxis           # grandeur de sortie (values inutilisé)
    axes: list
    values: np.ndarray
    origin: np.ndarray
    fixed: dict = field(default_factory=dict)       # symbole -> texte (« Tj = 25 °C »)
    sources: list = field(default_factory=list)     # courbes utilisées (« Graphique:Courbe »)
    warnings: list = field(default_factory=list)
    swapped: bool = False                           # x(y) depuis des courbes y(x)

    @property
    def shape(self) -> tuple:
        return self.values.shape

    def title(self) -> str:
        """« ID(VDS; VGS; Tj) »."""
        return f"{self.output.symbol}({'; '.join(a.symbol for a in self.axes)})"

    def summary(self) -> str:
        """« ID(VDS; VGS; Tj) · VGS : 8, 10, 12 V · Tj : 25, 175 °C · VDS = 20 V »."""
        parts = [self.title()]
        for axis in self.axes[1:]:
            parts.append(f"{axis.symbol} : " + ", ".join(f"{v:g}" for v in axis.values)
                         + (f" {axis.unit}" if axis.unit else ""))
        parts += list(self.fixed.values())
        return " · ".join(parts)

    def usage(self, name: str | None = None) -> str:
        """« table([F1]; VDS; VGS; …; Tj; …) » : appel dans une formule (model.signals)."""
        return (f"table([{name or self.name}]; {self.axes[0].symbol}"
                + "".join(f"; {a.symbol}; …" for a in self.axes[1:]) + ")")

    def counts(self) -> dict:
        """Nombre de cases par origine."""
        return {name: int(np.sum(self.origin == code)) for code, name in ORIGINS.items()}

    def axis_index(self, symbol: str) -> int:
        key = parameter_key(symbol)
        for index, axis in enumerate(self.axes):
            if axis.key == key:
                return index
        raise TableError(f"{self.title()} : pas de variable {symbol}")

    # ------------------------------------------------------------ courbes sources
    def locate(self, curve):
        """Indices de la courbe (compare.Curve) sur les axes de paramètres, ou None."""
        parameters = curve_parameters(curve)
        index = []
        for axis in self.axes[1:]:
            if axis.key not in parameters:
                return None
            value = parameters[axis.key][1] / _unit_scale(axis.unit)
            close = np.flatnonzero(np.isclose(axis.values, value, rtol=1e-6, atol=1e-12))
            if not close.size:
                return None
            index.append(int(close[0]))
        return tuple(index)

    def points(self, curve) -> tuple:
        """(x, y) relevés de la courbe dans les unités de la table (axes échangés au besoin)."""
        x, y = curve.x * curve.x_axis.scale, curve.y * curve.y_axis.scale
        if self.swapped:
            x, y = y, x
        return x / _unit_scale(self.axes[0].unit), y / _unit_scale(self.output.unit)

    # ------------------------------------------------------------ évaluation
    def __call__(self, *args):
        """f(x, p1, p2...) dans l'ordre des axes ; arguments diffusés (numpy) ; nan hors table."""
        if len(args) != len(self.axes):
            raise TableError(f"{self.title()} : {len(self.axes)} arguments attendus, "
                             f"{len(args)} donnés")
        from scipy.interpolate import RegularGridInterpolator
        arrays = np.broadcast_arrays(*[np.asarray(a, dtype=float) for a in args])
        with np.errstate(divide="ignore", invalid="ignore"):
            grid = [_space(a.values, a.log) for a in self.axes]
            points = np.stack([_space(v, a.log) for v, a in zip(arrays, self.axes)], axis=-1)
            values = _space(self.values, self.output.log)
            # un axe d'une seule valeur : seule cette valeur est dans la table
            single = [i for i, g in enumerate(grid) if len(g) == 1]
            inside = np.ones(points.shape[:-1], dtype=bool)
            for i in single:
                inside &= np.isclose(points[..., i], grid[i][0])
            keep = [i for i in range(len(grid)) if i not in single]
            values = values[tuple(slice(None) if i in keep else 0 for i in range(len(grid)))]
            if keep:
                function = RegularGridInterpolator([grid[i] for i in keep], values,
                                                   bounds_error=False, fill_value=np.nan)
                result = function(points[..., keep])
            else:
                result = np.full(points.shape[:-1], float(values))
            result = np.where(inside, np.reshape(result, inside.shape), np.nan)
            result = np.power(10.0, result) if self.output.log else result
            return result if result.ndim else float(result)

    def evaluate(self, x, **parameters):
        """f(x ; VGS=..., Tj=...) : paramètres par symbole (sans casse ni indices)."""
        given = {parameter_key(k): v for k, v in parameters.items()}
        args = [x]
        for axis in self.axes[1:]:
            if axis.key not in given:
                raise TableError(f"{self.title()} : valeur de {axis.symbol} manquante")
            args.append(given.pop(axis.key))
        if given:
            raise TableError(f"{self.title()} : variables inconnues {', '.join(given)}")
        return self(*args)

    # ------------------------------------------------------------ fichier
    def to_dict(self) -> dict:
        """Table écrite telle quelle (nan -> null), lisible sans ParamDigitizer."""
        values = np.where(np.isfinite(self.values), self.values, np.nan)
        return {"format": TABLE_FORMAT, "name": self.name, "output": self.output.to_dict()
                | {"values": None}, "axes": [a.to_dict() for a in self.axes],
                "values": _nested(values), "origin": self.origin.tolist(),
                "fixed": dict(self.fixed), "sources": list(self.sources),
                "warnings": list(self.warnings), "swapped": self.swapped}

    @classmethod
    def from_dict(cls, data: dict) -> "Table":
        out = data["output"]
        axes = [TableAxis.from_dict(a) for a in data["axes"]]
        shape = tuple(len(a.values) for a in axes)
        values = np.array(data["values"], dtype=float).reshape(shape)
        origin = np.array(data.get("origin", np.zeros(shape, int)), dtype=int).reshape(shape)
        return cls(data.get("name", ""), TableAxis(out.get("symbol", ""), out.get("unit", ""),
                                                   np.array([]), bool(out.get("log"))),
                   axes, values, origin, dict(data.get("fixed", {})),
                   list(data.get("sources", [])), list(data.get("warnings", [])),
                   bool(data.get("swapped")))


def _nested(values: np.ndarray):
    return [None if not np.isfinite(v) else float(v) for v in values] if values.ndim == 1 \
        else [_nested(v) for v in values]


def _space(values, log: bool):
    values = np.asarray(values, dtype=float)
    if not log:
        return values
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(values > 0, np.log10(np.where(values > 0, values, 1.0)), np.nan)


# ================================================================ sources
def component_curves(component, graphs=None) -> list:
    """Courbes (compare.Curve) d'un composant, celles des graphiques nommés s'ils sont donnés."""
    curves = compare.curves_of(export.component_dict(component), "composant ouvert")
    if graphs is not None:
        wanted = list(graphs)
        curves = [c for c in curves if c.graph in wanted]
    return curves


def network(curves) -> tuple:
    """
    Variables du réseau : ([(clé, symbole, unité, [valeurs SI])], {clé: texte des
    paramètres constants}). Un paramètre qui varie et manque à une courbe : TableError.
    """
    found = {}                                      # clé -> (symbole, {valeur: texte})
    per_curve = [curve_parameters(c) for c in curves]
    for parameters in per_curve:
        for key, (label, value) in parameters.items():
            symbol = label.split("=", 1)[0].strip()
            found.setdefault(key, (symbol, {}))[1].setdefault(round(value, 12), label)
    varying, fixed = [], {}
    for key, (symbol, values) in found.items():
        if len(values) == 1:
            if all(key in p for p in per_curve):
                fixed[symbol] = next(iter(values.values()))
            continue
        for curve, parameters in zip(curves, per_curve):
            if key not in parameters:
                raise TableError(f"« {curve.graph} / {curve.name} » : {symbol} inconnu "
                                 f"(les autres courbes ont {symbol} = "
                                 + ", ".join(f"{v:g}" for v in sorted(values)) + ")")
        unit = _label_unit(values.values())
        varying.append((key, symbol, unit, sorted(values)))
    # d'abord la variable du réseau (qui varie dans un même graphique), puis celles qui
    # varient d'un graphique à l'autre (ID(VDS; VGS; Tj) : un réseau en VGS par Tj)
    graphs = {}
    for curve, parameters in zip(curves, per_curve):
        graphs.setdefault(curve.graph, []).append(parameters)

    def within(key):
        return any(len({round(p[key][1], 12) for p in group}) > 1
                   for group in graphs.values())

    varying.sort(key=lambda v: not within(v[0]))
    return varying, fixed


def _label_unit(labels) -> str:
    """Unité du premier texte « VGS = 15 V » qui en a une."""
    for label in labels:
        rest = label.split("=", 1)[1].strip().split(" ", 1)
        if len(rest) == 2 and rest[1]:
            return rest[1]
    return ""


def _unit_scale(unit: str) -> float:
    try:
        return units.parse_unit(unit).scale if unit else 1.0
    except units.UnitError:
        return 1.0


def _increasing(x, y):
    """Partie strictement croissante de y(x) (pour l'échanger) : points qui dépassent tous
    les précédents. (x, y, nombre de points écartés)."""
    keep = np.zeros(len(y), dtype=bool)
    top = -np.inf
    for i, value in enumerate(y):
        if value > top:
            keep[i], top = True, value
    return x[keep], y[keep], int(len(y) - keep.sum())


# ================================================================ construction
def build(curves, name: str = "", x_values=None, count: int = DEFAULT_COUNT,
          parameters=None, swap: bool = False, extend: str = "none",
          x_min: float | None = None, x_max: float | None = None) -> Table:
    """
    Table depuis des courbes (compare.Curve) d'un ou plusieurs graphiques.
        x_values    grille de x (unité de l'axe X de la première courbe, ou de son axe Y
                    si swap) ; sinon count points de x_min à x_max (par défaut :
                    toute la plage relevée), en log sur un axe log
        parameters  ordre des variables (symboles) ; sinon ordre d'apparition
        swap        axes échangés : x(y) depuis y(x)
        extend      prolongement au-delà des points relevés (EXTENDS)
    """
    if extend not in EXTENDS:
        raise TableError(f"prolongement inconnu : {extend}")
    curves = list(curves)
    if not curves:
        raise TableError("aucune courbe")
    try:
        frame = compare.Frame.for_curves(curves)
    except compare.CompareError as error:
        raise TableError(str(error)) from None
    warnings = []
    data = []
    for curve in curves:
        x, y = frame.convert(curve)
        if swap:
            if np.median(np.diff(y)) < 0:           # courbe décroissante : parcourue à l'envers
                x, y = x[::-1], y[::-1]
            x, y, dropped = _increasing(x, y)
            if dropped:
                warnings.append(f"« {curve.graph} / {curve.name} » : {dropped} point(s) "
                                "écarté(s), la courbe n'est pas strictement croissante")
            x, y = y, x
        data.append((x, y))
    x_axis, y_axis = (frame.y_axis, frame.x_axis) if swap else (frame.x_axis, frame.y_axis)

    varying, fixed = network(curves)
    if parameters is not None:
        order = [parameter_key(p) for p in parameters]
        known = [v[0] for v in varying]
        unknown = [p for p, k in zip(parameters, order) if k not in known]
        if unknown:
            raise TableError(f"variables absentes des courbes : {', '.join(unknown)}")
        missing = [v[1] for v in varying if v[0] not in order]
        if missing:
            raise TableError(f"variables qui distinguent les courbes, à garder : "
                             f"{', '.join(missing)}")
        varying = sorted(varying, key=lambda v: order.index(v[0]))

    if x_values is None:
        xs = np.concatenate([x for x, _ in data])
        low, high = float(np.nanmin(xs)), float(np.nanmax(xs))
        low = low if x_min is None else float(x_min)
        high = high if x_max is None else float(x_max)
        if not high > low:
            raise TableError(f"plage de x vide ({low:g} à {high:g})")
        if count < 2:
            raise TableError("la grille de x demande au moins 2 points")
        if x_axis.log and low > 0:
            x_values = np.logspace(np.log10(low), np.log10(high), count)
        else:
            x_values = np.linspace(low, high, count)
    x_values = np.unique(np.asarray(x_values, dtype=float))
    if len(x_values) < 2:
        raise TableError("la grille de x demande au moins 2 valeurs")

    axes = [TableAxis(x_axis.quantity or "x", x_axis.unit, x_values, x_axis.log)]
    for key, symbol, unit, values in varying:
        scale = _unit_scale(unit)
        axes.append(TableAxis(symbol, unit, np.asarray(values) / scale))
    shape = tuple(len(a.values) for a in axes)
    values = np.full(shape, np.nan)
    origin = np.full(shape, EMPTY, dtype=int)

    cells = {}
    for curve, (x, y) in zip(curves, data):
        parameters_ = curve_parameters(curve)
        index = tuple(int(np.argmin(np.abs(np.asarray(v) - parameters_[k][1])))
                      for k, _, _, v in varying)
        if index in cells:
            raise TableError(f"deux courbes pour la même combinaison de paramètres : "
                             f"« {cells[index].graph} / {cells[index].name} » et "
                             f"« {curve.graph} / {curve.name} »")
        cells[index] = curve
        column = compare.value_at(x, y, _snap(x_values, x, x_axis.log), x_axis.log,
                                  y_axis.log)
        here = (slice(None),) + index
        origin[here] = np.where(np.isfinite(column), MEASURED, EMPTY)
        if extend != "none":
            extended = _extend(x, y, x_values, x_axis.log, y_axis.log, extend)
            outside = ~np.isfinite(column) & np.isfinite(extended)
            column = np.where(outside, extended, column)
            origin[here] = np.where(outside, EXTENDED, origin[here])
        values[here] = column

    _blend_missing(values, origin, axes, set(cells), y_axis.log, warnings)
    empty = int(np.sum(origin == EMPTY))
    if empty:
        warnings.append(f"{empty} case(s) vide(s) sur {values.size} (hors des points relevés)")
    extended = int(np.sum(origin == EXTENDED))
    if extended:
        warnings.append(f"{extended} case(s) prolongée(s) au-delà des points relevés")
    output = TableAxis(y_axis.quantity or "y", y_axis.unit, np.array([]), y_axis.log)
    title = name or f"{output.symbol}({'; '.join(a.symbol for a in axes)})"
    return Table(title, output, axes, values, origin, fixed,
                 [f"{c.graph}:{c.name}" for c in curves], warnings, swap)


def _snap(at, x, log: bool, tolerance: float = 1e-6):
    """Valeurs de la grille à moins de tolerance × étendue d'un bout de la courbe : posées
    sur ce bout (ID = 1e-7 A relevé pour 0 A : la case 0 A n'est pas hors de la courbe)."""
    xs = _space(x, log)
    xs = xs[np.isfinite(xs)]
    if len(xs) < 2:
        return at
    target = _space(at, log)
    span = xs.max() - xs.min()
    lo, hi = xs.min(), xs.max()
    near_lo = (target < lo) & (lo - target <= tolerance * span)
    near_hi = (target > hi) & (target - hi <= tolerance * span)
    out = np.array(at, dtype=float)
    out[near_lo] = np.power(10.0, lo) if log else lo
    out[near_hi] = np.power(10.0, hi) if log else hi
    return out


def _extend(x, y, at, log_x, log_y, mode):
    """Prolongement de y(x) hors de [x0, xn] : linéaire (pente des deux derniers points,
    dans l'espace des axes) ou constant."""
    xs, ys = _space(x, log_x), _space(y, log_y)
    valid = np.isfinite(xs) & np.isfinite(ys)
    xs, ys = xs[valid], ys[valid]
    target = _space(at, log_x)
    out = np.full(target.shape, np.nan)
    if len(xs) < 2:
        return out
    low, high = target < xs[0], target > xs[-1]
    if mode == "constant":
        out[low], out[high] = ys[0], ys[-1]
    else:
        out[low] = ys[0] + (target[low] - xs[0]) * _end_slope(xs, ys)
        out[high] = ys[-1] + (target[high] - xs[-1]) * _end_slope(xs[::-1], ys[::-1])
    return np.power(10.0, out) if log_y else out


def _end_slope(xs, ys) -> float:
    """
    Pente au bout xs[0] : vers le premier point d'abscisse distincte (points confondus en
    x, segment vertical d'un relevé : sinon division par zéro). Aucun : pente nulle.
    """
    span = abs(xs[-1] - xs[0])
    distinct = np.flatnonzero(np.abs(xs - xs[0]) > 1e-9 * span)
    if span == 0 or not len(distinct):
        return 0.0
    k = distinct[0]
    return float((ys[k] - ys[0]) / (xs[k] - xs[0]))


def _blend_missing(values, origin, axes, present: set, log_y: bool, warnings: list):
    """
    Combinaisons de paramètres sans courbe : interpolées le long d'un axe de paramètre
    entre les deux courbes voisines (linéaire en paramètre, en log sur une sortie log),
    case par case ; une combinaison qui n'a pas de voisines des deux côtés reste vide.
    """
    if len(axes) < 2:
        return
    shape = values.shape[1:]
    missing = [i for i in np.ndindex(shape) if i not in present]
    if not missing:
        return
    filled = []
    for index in missing:
        for dim in range(len(shape)):
            line = [index[:dim] + (k,) + index[dim + 1:] for k in range(shape[dim])]
            below = [j for j in range(index[dim]) if line[j] in present]
            above = [j for j in range(index[dim] + 1, shape[dim]) if line[j] in present]
            if not below or not above:
                continue
            lo, hi = below[-1], above[0]
            p = axes[dim + 1].values
            weight = (p[index[dim]] - p[lo]) / (p[hi] - p[lo])
            a = _space(values[(slice(None),) + line[lo]], log_y)
            b = _space(values[(slice(None),) + line[hi]], log_y)
            column = (1 - weight) * a + weight * b
            column = np.power(10.0, column) if log_y else column
            here = (slice(None),) + index
            values[here] = column
            origin[here] = np.where(np.isfinite(column), BLENDED, EMPTY)
            filled.append(index)
            break
    for index in filled:
        present.add(index)
    if filled:
        warnings.append(f"{len(filled)} combinaison(s) de paramètres sans courbe, "
                        "interpolée(s) entre courbes voisines")
    left = len(missing) - len(filled)
    if left:
        warnings.append(f"{left} combinaison(s) de paramètres sans courbe ni voisines "
                        "pour l'interpoler : vide(s)")


# ================================================================ définition enregistrée
@dataclass
class TableDef:
    """
    Fonction tabulée d'un composant (Component.tables, enregistrée dans le projet, hors
    de la pile d'annulation) : recette, la table est reconstruite depuis les courbes.
    Graphiques désignés par leur nom.
    """
    name: str = "F1"
    graphs: list = field(default_factory=list)
    swap: bool = False
    extend: str = "none"
    count: int = DEFAULT_COUNT
    x_min: float | None = None          # None : plage relevée
    x_max: float | None = None

    def build(self, component) -> Table:
        missing = [g for g in self.graphs if g not in {x.name for x in component.graphs}]
        if missing:
            raise TableError("graphique(s) introuvable(s) : " + ", ".join(missing))
        curves = component_curves(component, self.graphs)
        if not curves:
            raise TableError("aucune courbe calibrée dans les graphiques choisis"
                             if self.graphs else "aucun graphique choisi")
        return build(curves, self.name, count=self.count, swap=self.swap,
                     extend=self.extend, x_min=self.x_min, x_max=self.x_max)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TableDef":
        keys = cls.__dataclass_fields__
        return cls(**{k: v for k, v in data.items() if k in keys})


def compatible_graphs(component, graph) -> list:
    """
    Graphiques calibrés de même type (groups.kind_of : sortie, diode, SOA...) et de mêmes
    dimensions (X, Y) que graph, lui compris, dans l'ordre : un même réseau relevé à
    plusieurs températures (ID(VDS) à 25 et 175 °C), pas l'aire de sécurité ni le transfert.
    """
    from . import groups

    def key(g):
        return (groups.kind_of(g), compare.characteristic_of(
            compare.Axis(g.x_axis.quantity, g.x_axis.unit, False),
            compare.Axis(g.y_axis.quantity, g.y_axis.unit, False)))
    wanted = key(graph)
    return [g for g in component.graphs
            if g.calibration is not None and key(g) == wanted]
