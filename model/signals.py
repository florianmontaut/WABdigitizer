# model/signals.py
"""
Calculs entre signaux (voies calculées, « MATH » d'un oscilloscope) : formules sur les
courbes d'un composant, évaluées avec le moteur de formules partagé (paquet formules,
celui du GLviewer et de loggerFPGA).

    P   = [Vce]*[Ic]                    puissance instantanée (unité déduite : W)
    E   = integ([Vce]*[Ic]; 0; 2e-6)    énergie entre deux instants (nombre, J)
    dV  = deriv([Vce])                  dérivée (V/s)
    Vm  = movavg([Vce]; 15)             moyenne glissante sur 15 points

Désignation des signaux (courbes d'un graphique calibré, en unités physiques) :
    [Vce]          graphique d'une seule courbe, par son nom (ou courbe de nom unique)
    [Graphique:Courbe]   une courbe d'un graphique
    [P]            voie calculée définie plus haut dans la liste
    time, t        temps (abscisse, s)
Fonctions de formules : sin cos tan exp log log10 sqrt abs, max min sum avg, tables
interp / steps, conditions (formules 0.2) : < <= > >= == !=, and / or / not,
if(condition; si vrai; si faux = nan), constante nan. Ajoutées (abscisses irrégulières, temps réel des points) :
    deriv(x)                  dérivée
    integ(x)                  intégrale cumulée depuis le début
    integ(x; t1; t2)          intégrale entre deux instants (nombre)
    mean(x), mean(x; t1; t2)  moyenne pondérée par le temps (nombre)
    rms(x), rms(x; t1; t2)    valeur efficace (nombre)
    pkpk(x), pkpk(x; t1; t2)  crête-crête (nombre)
    movavg(x; n)              moyenne glissante centrée sur n points
    curve([courbe]; x)        caractéristique d'un composant y(x) : courbe du composant
                              ouvert ou de la librairie (curve([S25K420]; [Current]))
    curve([courbe]; y; inverse)  courbe réciproque x(y) (courbe strictement monotone) :
                              courant de la varistance à sa tension
    curve([courbe]; x; VGE; 15; Tj; 125)  courbe choisie par ses paramètres (condition
                              ou nom de la courbe : « VGE = 15 V, Tj = 125 °C ») ; une
                              valeur entre deux courbes : courbe interpolée (VGS; 8.5)
    table([F1]; x; VGS; [Vgs]; Tj; 125)  fonction tabulée (model.tables) : x puis chaque
                              paramètre « symbole; valeur », valeur nombre (SI) ou signal

Courbes de composants (curve) : [Référence] (composant d'une seule courbe),
[Référence:Courbe], [Référence:Graphique], [Référence:Graphique:Courbe] ; les courbes du
composant ouvert aussi sans référence ([Graphique:Courbe], [Courbe]). Interpolation dans
l'espace de la courbe (log10 sur un axe log, comme interp et la comparaison), nan hors de
la plage relevée ; x converti dans l'unité de l'axe X de la courbe si les dimensions
concordent ; résultat dans l'unité de son axe Y (axes échangés pour la réciproque).

Signaux non synchrones (GLviewer, model/computed.py) : les signaux utilisés sont
interpolés sur une base de temps, la plus fine d'entre eux sur leur intervalle commun
(ou un pas propre) ; nan hors de cet intervalle, pas d'extrapolation ; trous comblés et
signaux plus lents signalés. Unité : saisie, sinon déduite de la formule (analyse
dimensionnelle de formules ; deriv / integ divisent / multiplient par s).
"""
import dataclasses
import re
from dataclasses import asdict, dataclass, field

import numpy as np
import formules
from formules import FormulaError, Interpreter, units
from formules.nodes import ChannelNode, FuncNode

from . import compare, export
from .parameters import PAIR, SYMBOL_ALIASES, parameter_key, resolve

TIME_NAMES = ("time", "t")
AUTO, PERIOD = "auto", "period"
MAX_POINTS = 2_000_000
# nom -> (nombres d'arguments admis, description)
EXTRA_FUNCTIONS = {
    "deriv": ((1,), "dérivée"),
    "integ": ((1, 3), "intégrale cumulée, ou entre t1 et t2"),
    "mean": ((1, 3), "moyenne pondérée par le temps"),
    "rms": ((1, 3), "valeur efficace"),
    "pkpk": ((1, 3), "crête-crête"),
    "movavg": ((2,), "moyenne glissante sur n points"),
}
CURVE = "curve"                         # curve([courbe]; x) : caractéristique d'un composant
CURVE_OPTIONS = ("inverse",)            # curve([courbe]; y; inverse) : courbe réciproque x(y)
TABLE = "table"                         # table([fonction]; x; VGS; 15; Tj; [Tj]) : fonction tabulée
FUNCTIONS_HELP = (
    "Signaux entre crochets : [Vce], [Graphique:Courbe] ; time ou t : temps (s). "
    "Fonctions : sin cos tan exp log log10 sqrt abs ; max min sum avg ; interp, steps ; "
    "conditions : < <= > >= == !=, and or not, if(condition; si vrai; si faux), nan ; "
    + " ; ".join(f"{n} ({t})" for n, (_, t) in EXTRA_FUNCTIONS.items())
    + " ; curve([Référence]; x) (courbe d'un composant ouvert ou de la librairie : "
    "[Référence], [Référence:Courbe], [Référence:Graphique:Courbe] ; "
    "curve([Référence]; y; inverse) : courbe réciproque ; "
    "curve([Référence]; x; VGE; 15) : courbe à VGE = 15 V) ; "
    "table([F1]; x; VGS; 15; Tj; [Tj]) (fonction tabulée du composant ouvert, ou "
    "[Référence:F1] de la librairie ; paramètres nombres ou signaux). "
    "Arguments séparés par « ; » (integ(x; t1; t2)), nombres en unités SI (2e-6).")


@dataclass
class Signal:
    """Courbe en unités physiques : abscisses croissantes (temps), valeurs, unité."""
    name: str
    t: np.ndarray
    y: np.ndarray
    unit: str = ""
    source: str = ""
    color: str = "#808080"


@dataclass
class ComputedCurve:
    """Voie calculée d'un composant (enregistrée dans le projet)."""
    name: str = "M1"
    formula: str = ""
    unit: str = ""                     # vide : déduite de la formule
    base: str = AUTO                   # AUTO : signal le plus fin ; PERIOD : pas propre
    period: float = 1e-8               # s
    color: str = "#ff8c00"
    visible: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ComputedCurve":
        keys = cls.__dataclass_fields__
        return cls(**{k: v for k, v in data.items() if k in keys})


@dataclass
class Result:
    """Résultat d'une voie calculée : signal, ou nombre (integ(x; t1; t2)...) ; erreur."""
    name: str
    t: np.ndarray | None = None
    y: np.ndarray | None = None
    value: float | None = None         # résultat scalaire
    unit: str = ""
    error: str = ""
    warnings: list = field(default_factory=list)
    color: str = "#ff8c00"

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def signal(self) -> Signal | None:
        if self.y is None or self.t is None:
            return None
        return Signal(self.name, self.t, self.y, self.unit, "calcul", self.color)


# ================================================================ signaux d'un composant
def component_signals(component) -> dict:
    """
    Signaux d'un composant : clé de la formule -> Signal. Chaque courbe d'un graphique
    calibré : « Graphique:Courbe », et « Graphique » s'il n'a qu'une courbe, « Courbe » si
    son nom est unique dans le composant.
    """
    out, counts = {}, {}
    curves = []
    for graph in component.graphs:
        if graph.calibration is None:
            continue
        usable = [d for d in graph.datasets if len(d.pixels) >= 2]
        for dataset in usable:
            data = dataset.data(graph.calibration)
            order = np.argsort(data[:, 0], kind="stable")
            t, y = data[order, 0], data[order, 1]
            keep = np.r_[True, np.diff(t) > 0]          # abscisses strictement croissantes
            signal = Signal(dataset.name, t[keep], y[keep], graph.y_axis.unit,
                            f"{graph.name}:{dataset.name}", dataset.color)
            curves.append((graph, dataset, signal, len(usable)))
            counts[dataset.name] = counts.get(dataset.name, 0) + 1
    for graph, dataset, signal, n in curves:
        out[f"{graph.name}:{dataset.name}"] = signal
        if n == 1:
            out.setdefault(graph.name, signal)
    for graph, dataset, signal, n in curves:
        if counts[dataset.name] == 1:
            out.setdefault(dataset.name, signal)
    return out


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


def _find(signals: dict, name: str):
    """Signal désigné (nom exact, sinon sans casse ni espaces multiples)."""
    if name in signals:
        return signals[name]
    wanted = _key(name)
    return next((s for k, s in signals.items() if _key(k) == wanted), None)


# ================================================================ courbes de composants
def curve_keys(curves: list, prefix: str = "") -> dict:
    """
    Noms -> courbes désignées (courbes de compare.curves_of d'un composant) :
    Graphique:Courbe, Courbe (courbes de ce nom), Graphique (ses courbes), et le composant
    seul (toutes ses courbes) quand prefix est donné ; chacun précédé de « prefix: ».
    Un nom qui désigne plusieurs courbes se précise par leurs paramètres (select).
    """
    out = {}

    def add(key, selected):
        out.setdefault(f"{prefix}:{key}" if prefix and key else prefix or key, selected)

    for curve in curves:
        add(f"{curve.graph}:{curve.name}",
            [c for c in curves if c.graph == curve.graph and c.name == curve.name])
    for curve in curves:
        add(curve.name, [c for c in curves if c.name == curve.name])
        add(curve.graph, [c for c in curves if c.graph == curve.graph])
    if prefix and curves:
        add("", list(curves))
    return out


def curve_parameters(curve, declared=None) -> dict:
    """
    Paramètres d'une courbe : clé -> (texte, valeur en SI ; préfixe appliqué : 100 mA ->
    0,1). Ceux déclarés par son graphique d'abord (compare.Curve.parameters, ou declared :
    [(symbole, unité, valeur)]), puis ceux de sa condition et de son nom (« VGE = 15 V,
    Tj = 25 °C ») pour les clés non déclarées.
    """
    if declared is None:
        declared = getattr(curve, "parameters", ())
    if getattr(curve, "declared", False):          # graphique déclaré : rien d'autre
        return resolve(declared)
    return resolve(declared, curve.condition, curve.name)


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-6 * max(abs(a), abs(b)) + 1e-15


def _choices(curves) -> str:
    """« VGE = 8 V, 15 V ; Tj = 25 °C » : valeurs qui distinguent les courbes."""
    found = {}
    for curve in curves:
        for key, (label, _) in curve_parameters(curve).items():
            found.setdefault(key, [])
            if label not in found[key]:
                found[key].append(label)
    parts = [" | ".join(labels) for labels in found.values() if len(labels) > 1]
    return " ; ".join(parts)


def select(curves: list, ref: str, wanted: list, notes: list | None = None):
    """
    La courbe désignée par [ref] et les paramètres (symbole, valeur SI) donnés : une
    seule doit convenir, sinon FormulaError qui dit comment préciser. Une valeur absente
    mais encadrée par deux courbes donne une courbe interpolée entre elles (blend),
    paramètre par paramètre (bilinéaire pour deux paramètres) ; notes reçoit le détail.
    """
    chosen = list(curves)
    for index, (symbol, value) in enumerate(wanted):
        key = parameter_key(symbol)
        valued = [(curve_parameters(c)[key], c) for c in chosen if key in curve_parameters(c)]
        keep = [c for (_, v), c in valued if _same(v, value)]
        if keep:
            chosen = keep
            continue
        known = sorted({(v, label) for (label, v), _ in valued})
        below = [k for k in known if k[0] < value]
        above = [k for k in known if k[0] > value]
        if not below or not above:
            raise FormulaError(
                f"curve([{ref}]) : aucune courbe à {symbol} = {value:g} ("
                + (", ".join(label for _, label in known) + " ; interpolation seulement "
                   "entre deux valeurs, pas au-delà" if known
                   else f"{symbol} inconnu des conditions de ces courbes") + ")")
        (low, low_label), (high, high_label) = below[-1], above[0]
        rest = wanted[index + 1:]
        lower = select([c for (_, v), c in valued if _same(v, low)], ref, rest, notes)
        upper = select([c for (_, v), c in valued if _same(v, high)], ref, rest, notes)
        weight = (value - low) / (high - low)
        if notes is not None:
            notes.append(f"curve([{ref}]) : courbe interpolée à {symbol} = {value:g}, "
                         f"entre {low_label} et {high_label}")
        return blend(lower, upper, weight, f"{symbol} = {value:g}")
    if len(chosen) > 1:
        names = ", ".join(f"[{c.graph}:{c.name}]" for c in chosen[:6])
        hint = _choices(chosen)
        raise FormulaError(f"curve([{ref}]) : {len(chosen)} courbes ({names}) ; précisez "
                           + (f"un paramètre, curve([{ref}]; x; symbole; valeur) : {hint}"
                              if hint else "la courbe, [Référence:Graphique:Courbe]"))
    return chosen[0]


def blend(a, b, weight: float, label: str = ""):
    """
    Courbe entre deux courbes de mêmes axes : y = (1 - weight)·ya + weight·yb à chaque x
    (en log sur un axe Y log), sur leur plage commune de x, aux abscisses des deux
    (interpolation exacte entre deux points). compare.Curve.
    """
    lo, hi = max(a.x[0], b.x[0]), min(a.x[-1], b.x[-1])
    if hi <= lo:
        raise FormulaError(f"courbes {a.name} et {b.name} sans plage de x commune : "
                           "interpolation impossible")
    x = np.unique(np.r_[a.x, b.x])
    x = x[(x >= lo) & (x <= hi)]
    ya = curve_value(a, x)
    yb = curve_value(b, x)
    with np.errstate(divide="ignore", invalid="ignore"):
        if a.y_axis.log:
            y = 10 ** ((1 - weight) * np.log10(ya) + weight * np.log10(yb))
        else:
            y = (1 - weight) * ya + weight * yb
    keep = np.isfinite(y)
    name = label or f"{a.name} / {b.name}"
    return dataclasses.replace(a, name=f"{name} (interpolée)", condition=name,
                               parameters=(), x=x[keep], y=y[keep])


class CurveTables:
    """
    Courbes de composants utilisables par curve([nom]; x) : celles du composant ouvert
    (sans préfixe, ou précédées de sa référence), puis celles de la librairie (précédées
    de la référence de leur composant). La librairie n'est lue qu'au premier besoin.
    """

    def __init__(self, component=None, folder=None):
        self.component = component
        self.folder = folder
        self.errors = []                    # fichiers de la librairie illisibles
        self._local = None
        self._library = None
        self._local_tables = None
        self._library_tables = None
        self.table_errors = {}              # fonction du composant -> erreur

    @property
    def local(self) -> dict:
        if self._local is None:
            self._local = {}
            if self.component is not None:
                sheet = export.component_dict(self.component)
                curves = compare.curves_of(sheet, "composant ouvert")
                self._local = curve_keys(curves)
                reference = sheet.get("part_number") or sheet.get("name")
                if reference:
                    for key, selected in curve_keys(curves, reference).items():
                        self._local.setdefault(key, selected)
        return self._local

    @property
    def library(self) -> dict:
        if self._library is None:
            self._library = {}
            if self.folder is not None:
                try:
                    curves, self.errors = compare.load_files(compare.library_files(self.folder))
                except OSError as error:
                    curves, self.errors = [], [str(error)]
                by_source = {}
                for curve in curves:
                    by_source.setdefault(curve.source, []).append(curve)
                for group in by_source.values():
                    for key, selected in curve_keys(group, group[0].component).items():
                        self._library.setdefault(key, selected)
        return self._library

    def find(self, name: str):
        """Courbes désignées ([compare.Curve]) ou None : composant ouvert d'abord."""
        return _find(self.local, name) or _find(self.library, name)

    # ------------------------------------------------------------ fonctions tabulées
    @property
    def local_tables(self) -> dict:
        """Fonctions tabulées du composant ouvert : nom, et « Référence:nom »."""
        if self._local_tables is None:
            from .tables import TableError
            self._local_tables, self.table_errors = {}, {}
            component = self.component
            reference = component.part_number or component.name if component else ""
            for definition in getattr(component, "tables", []):
                try:
                    table = definition.build(component)
                except TableError as error:
                    self.table_errors[definition.name] = str(error)
                    continue
                self._local_tables.setdefault(definition.name, table)
                if reference:
                    self._local_tables.setdefault(f"{reference}:{definition.name}", table)
        return self._local_tables

    @property
    def library_tables(self) -> dict:
        """Fonctions tabulées des fiches de la librairie : « Référence:nom »."""
        if self._library_tables is None:
            from .tables import Table
            self._library_tables = {}
            if self.folder is not None:
                try:
                    paths = compare.library_files(self.folder)
                except OSError:
                    paths = []
                for path in paths:
                    try:
                        sheet = compare.sheet_of(path, tables=True)
                    except compare.CompareError:
                        continue
                    reference = sheet.get("part_number") or sheet.get("name") or ""
                    for data in sheet.get("tables", []):
                        try:
                            table = Table.from_dict(data)
                        except (KeyError, TypeError, ValueError):
                            continue
                        self._library_tables.setdefault(f"{reference}:{table.name}", table)
        return self._library_tables

    def find_table(self, name: str):
        """Fonction tabulée désignée (model.tables.Table) ou None : composant ouvert d'abord."""
        return _find(self.local_tables, name) or _find(self.library_tables, name)

    def table_names(self) -> list:
        return list(dict.fromkeys([*self.local_tables, *self.library_tables]))

    def names(self) -> list:
        return list(dict.fromkeys([*self.local, *self.library]))


@dataclass
class CurveCall:
    """Appel curve([nom]; x; ...) lu dans la formule."""
    node: FuncNode
    options: set
    parameters: list                    # [(symbole, valeur)]


def _constant(node, what: str) -> float:
    try:
        value = formules.evaluate(node, {})
    except FormulaError:
        value = None
    if value is None or np.ndim(value) != 0:
        raise FormulaError(f"{what} : un nombre est attendu")
    return float(value)


def _curve_call(node: FuncNode) -> CurveCall:
    """
    curve([nom]; x), puis des options (inverse) et des paramètres « symbole; valeur »
    (VGE; 15 ; Tj; 125), dans n'importe quel ordre.
    """
    args = node.args
    if len(args) < 2 or not isinstance(args[0], ChannelNode):
        raise FormulaError("curve([courbe]; x) : une courbe entre crochets puis "
                           "l'abscisse, séparées par « ; »")
    options, parameters = set(), []
    rest = list(args[2:])
    while rest:
        item = rest.pop(0)
        if not isinstance(item, formules.VariableNode):
            raise FormulaError(f"curve([{args[0].name}]; x; ...) : option ("
                               + ", ".join(CURVE_OPTIONS) + ") ou paramètre « symbole; "
                               "valeur » attendu (VGE; 15)")
        if item.name.lower() in CURVE_OPTIONS:
            options.add(item.name.lower())
            continue
        if not rest:
            raise FormulaError(f"curve([{args[0].name}]) : valeur manquante après "
                               f"{item.name} (« {item.name}; 15 ») ; options possibles : "
                               + ", ".join(CURVE_OPTIONS))
        parameters.append((item.name, _constant(rest.pop(0), f"valeur de {item.name}")))
    return CurveCall(node, options, parameters)


@dataclass
class TableCall:
    """Appel table([nom]; x; symbole; valeur; ...) lu dans la formule."""
    node: FuncNode
    pairs: list                         # [(symbole, nœud de la valeur)]


def _table_call(node: FuncNode) -> TableCall:
    """table([nom]; x), puis des paires « symbole; valeur » (nombre ou signal)."""
    args = node.args
    if len(args) < 2 or not isinstance(args[0], ChannelNode):
        raise FormulaError("table([fonction]; x; ...) : une fonction tabulée entre crochets "
                           "puis l'abscisse, séparées par « ; »")
    rest = list(args[2:])
    if len(rest) % 2:
        raise FormulaError(f"table([{args[0].name}]; x; ...) : paramètres par paires "
                           "« symbole; valeur » (VGS; 15 ; Tj; [Tj])")
    pairs = []
    for symbol, value in zip(rest[::2], rest[1::2]):
        if not isinstance(symbol, formules.VariableNode):
            raise FormulaError(f"table([{args[0].name}]) : symbole de paramètre attendu "
                               "avant chaque valeur (VGS; 15)")
        pairs.append((symbol.name, value))
    return TableCall(node, pairs)


def _curve_calls(tree) -> tuple:
    """
    (identifiants, signaux entre crochets, appels curve) de la formule : le premier
    argument de curve désigne une courbe, les suivants l'abscisse puis des options et
    paramètres, qui ne sont pas des signaux.
    """
    names, channels, calls = set(), set(), []

    def walk(node):
        if isinstance(node, formules.VariableNode):
            if node.name not in formules.CONSTANTS:
                names.add(node.name)
        elif isinstance(node, ChannelNode):
            channels.add(node.name)
        elif isinstance(node, FuncNode):
            args = node.args
            if node.func.lower() == CURVE:
                calls.append(_curve_call(node))
                args = args[1:2]
            elif node.func.lower() == TABLE:
                call = _table_call(node)
                calls.append(call)
                args = [args[1]] + [value for _, value in call.pairs]
            for arg in args:
                walk(arg)
        else:
            for value in vars(node).values():
                if hasattr(value, "__dataclass_fields__"):
                    walk(value)

    walk(tree)
    return names, channels, calls


def _curve_inputs(calls, tables, input_units: dict, warnings: list) -> dict:
    """
    id(appel) -> (courbe, facteur appliqué à x) : courbe choisie par son nom et ses
    paramètres, réciproque si demandé ; x converti dans l'unité de l'axe X de la courbe
    quand les dimensions concordent (mA -> A), signalé sinon.
    """
    out = {}
    for call in calls:
        if isinstance(call, TableCall):
            out[id(call.node)] = _table_input(call, tables, input_units, warnings)
            continue
        node = call.node
        ref = node.args[0].name
        curves = tables.find(ref) if tables is not None else None
        if not curves:
            known = tables.names() if tables is not None else []
            shown = ", ".join(f"[{k}]" for k in known[:12]) + (" ..." if len(known) > 12
                                                               else "")
            raise FormulaError(f"courbe inconnue : [{ref}] (courbes : {shown or 'aucune'})")
        curve = select(curves, ref, call.parameters, warnings)
        if "inverse" in call.options:
            curve = inverse(curve, ref)
        factor = 1.0
        analyser = _Analyser(input_units)
        unit = analyser.visit(node.args[1])
        wanted = curve.x_axis.parsed
        if unit is not None and not unit.literal and wanted is not None:
            if unit.dims == wanted.dims:
                factor = unit.scale / wanted.scale
            else:
                warnings.append(f"curve([{ref}]) : x en {describe_unit(unit)}, la courbe "
                                f"attend des {curve.x_axis.unit} (non converti)")
        out[id(node)] = (curve, factor)
    return out


def _factor(node, wanted_unit: str, what: str, input_units: dict, warnings: list) -> float:
    """
    Facteur vers l'unité wanted_unit d'une valeur de la formule : signal d'unité connue
    converti (mA -> A), nombre seul en SI ; dimensions différentes : signalé, non converti.
    """
    from .parameters import unit_scale
    target = unit_scale(wanted_unit)
    unit = _Analyser(input_units).visit(node)
    if unit is None:
        return 1.0
    if unit.literal:
        return 1.0 / target
    try:
        wanted = units.parse_unit(wanted_unit) if wanted_unit else None
    except (units.UnitError, ValueError):
        wanted = None
    if wanted is None:
        return 1.0
    if unit.dims == wanted.dims:
        return unit.scale / wanted.scale
    warnings.append(f"{what} en {describe_unit(unit)}, {wanted_unit} attendu (non converti)")
    return 1.0


def _table_input(call: TableCall, tables, input_units: dict, warnings: list) -> tuple:
    """
    (table, [(nœud, facteur)] dans l'ordre de ses axes) : fonction désignée, paramètres
    rangés d'après leurs symboles (sans casse ni indices), valeurs converties.
    """
    node = call.node
    ref = node.args[0].name
    table = tables.find_table(ref) if tables is not None else None
    if table is None:
        known = tables.table_names() if tables is not None else []
        error = getattr(tables, "table_errors", {}).get(ref)
        if error:
            raise FormulaError(f"table([{ref}]) : fonction non construite ({error})")
        raise FormulaError(f"fonction tabulée inconnue : [{ref}] (fonctions : "
                           + (", ".join(f"[{k}]" for k in known[:12]) or "aucune") + ")")
    given = {}
    for symbol, value in call.pairs:
        key = parameter_key(symbol)
        if key in given:
            raise FormulaError(f"table([{ref}]) : {symbol} donné deux fois")
        given[key] = (symbol, value)
    expected = [a.symbol for a in table.axes[1:]]
    usage = f"table([{ref}]; {table.axes[0].symbol}" + "".join(
        f"; {s}; …" for s in expected) + ")"
    unknown = [s for k, (s, _) in given.items() if k not in {a.key for a in table.axes[1:]}]
    if unknown:
        raise FormulaError(f"table([{ref}]) : {', '.join(unknown)} n'est pas une variable "
                           f"de {table.title()} ; écrire {usage}")
    missing = [a.symbol for a in table.axes[1:] if a.key not in given]
    if missing:
        raise FormulaError(f"table([{ref}]) : valeur de {', '.join(missing)} manquante ; "
                           f"écrire {usage}")
    inputs = [(node.args[1], _factor(node.args[1], table.axes[0].unit,
                                     f"table([{ref}]) : x", input_units, warnings))]
    for axis in table.axes[1:]:
        symbol, value = given[axis.key]
        inputs.append((value, _factor(value, axis.unit, f"table([{ref}]) : {symbol}",
                                      input_units, warnings)))
    return table, inputs


def inverse(curve, ref: str = ""):
    """
    Courbe réciproque x(y) (compare.Curve, axes échangés) : la courbe doit être
    strictement monotone, sinon la réciproque serait ambiguë.
    """
    steps = np.diff(curve.y)
    if np.all(steps > 0):
        order = slice(None)
    elif np.all(steps < 0):
        order = slice(None, None, -1)
    else:
        raise FormulaError(f"curve([{ref}]; y; inverse) : la courbe n'est pas strictement "
                           "monotone, sa réciproque est ambiguë")
    return dataclasses.replace(curve, x_axis=curve.y_axis, y_axis=curve.x_axis,
                               x=curve.y[order], y=curve.x[order])


def describe_unit(unit) -> str:
    return unit.text or units.dims_text(unit.dims) or "sans unité"


def curve_value(curve, x):
    """y(x) d'une courbe (compare.Curve), dans l'espace de ses axes ; nan hors plage."""
    return compare.value_at(curve.x, curve.y, x, curve.x_axis.log, curve.y_axis.log)


# ================================================================ interprète
def _window(t, y, t1, t2):
    """Points de (t, y) entre t1 et t2, bornes comprises (valeurs interpolées)."""
    t1, t2 = sorted((float(t1), float(t2)))
    inside = (t > t1) & (t < t2)
    ends = np.interp([t1, t2], t, y, left=np.nan, right=np.nan)
    return np.r_[t1, t[inside], t2], np.r_[ends[0], y[inside], ends[1]]


def _trapz(t, y):
    ok = np.isfinite(y)
    t, y = t[ok], y[ok]
    if len(t) < 2:
        return np.nan
    return float(np.sum((y[1:] + y[:-1]) / 2 * np.diff(t)))


class SignalInterpreter(Interpreter):
    """Interprète de formules + fonctions qui ont besoin du temps réel des points."""

    def __init__(self, t: np.ndarray, curves: dict | None = None):
        super().__init__()
        self.t = t
        self.curves = curves or {}          # id(appel curve) -> (courbe, facteur de x)

    def visit_FuncNode(self, node: FuncNode):
        name = node.func.lower()
        if name == TABLE:
            table, inputs = self.curves[id(node)]
            values = [self.visit(n).value for n, _ in inputs]
            factors = [f for _, f in inputs]
            return self.compute(name, lambda v: table(*[np.asarray(a, float) * f
                                                        for a, f in zip(v, factors)]), values)
        if name == CURVE:
            curve, factor = self.curves[id(node)]
            x = self.visit(node.args[1]).value
            return self.compute(name, lambda v: curve_value(curve, np.asarray(v[0], float)
                                                            * factor), [x])
        if name not in EXTRA_FUNCTIONS:
            return super().visit_FuncNode(node)
        arities, _ = EXTRA_FUNCTIONS[name]
        args = [self.visit(a).value for a in node.args]
        if len(args) not in arities:
            raise FormulaError(f"La fonction « {name} » attend "
                               f"{' ou '.join(str(a) for a in arities)} argument(s), "
                               f"{len(args)} donné(s)")
        if np.ndim(args[0]) == 0:
            raise FormulaError(f"La fonction « {name} » s'applique à un signal, pas à un nombre")
        t = self.t
        if name == "movavg":
            n = args[1]
            if np.ndim(n) != 0 or n < 1 or n != int(n):
                raise FormulaError("movavg(x; n) : n doit être un entier >= 1")
            kernel = np.ones(int(n))
            return self.compute(name, lambda x: np.convolve(x[0], kernel, "same")
                                / np.convolve(np.ones_like(x[0]), kernel, "same"), args)
        if name == "deriv":
            return self.compute(name, lambda x: np.gradient(x[0], t), args)
        if len(args) == 3:
            if np.ndim(args[1]) or np.ndim(args[2]):
                raise FormulaError(f"{name}(x; t1; t2) : t1 et t2 sont des instants (nombres)")
            tt, yy = _window(t, np.asarray(args[0], float), args[1], args[2])
        else:
            tt, yy = t, np.asarray(args[0], float)
        if name == "integ" and len(args) == 1:
            def cumulative(x):
                y = np.nan_to_num(np.asarray(x[0], float))
                return np.r_[0.0, np.cumsum((y[1:] + y[:-1]) / 2 * np.diff(t))]
            return self.compute(name, cumulative, args)
        span = tt[-1] - tt[0]
        if name == "integ":
            return self.compute(name, lambda _: _trapz(tt, yy), args)
        if name == "mean":
            return self.compute(name, lambda _: _trapz(tt, yy) / span, args)
        if name == "rms":
            return self.compute(name, lambda _: np.sqrt(_trapz(tt, yy ** 2) / span), args)
        return self.compute(name, lambda _: np.nanmax(yy) - np.nanmin(yy), args)   # pkpk


# ================================================================ unités
class _Analyser(units._Analyser):
    """Analyse des unités de formules + fonctions ajoutées (comme loggerFPGA) et « t »."""

    def __init__(self, input_units: dict, curves: dict | None = None):
        super().__init__(input_units)
        self.curves = curves or {}          # id(appel curve) -> (courbe, facteur)

    def visit(self, node):
        if isinstance(node, formules.VariableNode) and node.name in TIME_NAMES:
            return units.Unit(units.parse_unit("s").dims, text="s")
        return super().visit(node)

    def function(self, node):
        name = node.func.lower()
        if name == TABLE:
            entry = self.curves.get(id(node))
            if entry is None:
                return None
            table, inputs = entry
            for n, _ in inputs:
                self.visit(n)
            try:
                unit = units.parse_unit(table.output.unit)
            except (units.UnitError, ValueError):
                self.note(f"table([{node.args[0].name}]) : unité « {table.output.unit} » "
                          "non reconnue : unité du résultat non déterminée")
                return None
            return units.Unit(unit.dims, unit.scale, table.output.unit)
        if name == CURVE:
            self.visit(node.args[1])
            curve = self.curves.get(id(node), (None,))[0]
            if curve is None:
                return None
            unit = curve.y_axis.parsed
            if unit is None:
                self.note(f"curve([{node.args[0].name}]) : unité « {curve.y_axis.unit} » de "
                          "la courbe non reconnue : unité du résultat non déterminée")
                return None
            return units.Unit(unit.dims, unit.scale, curve.y_axis.unit)
        if name not in EXTRA_FUNCTIONS:
            return super().function(node)
        arg = self.visit(node.args[0]) if node.args else None
        if arg is None:
            return None
        if name in ("deriv", "integ"):
            sign = -1 if name == "deriv" else 1
            dims = list(arg.dims)
            dims[units.BASE_SYMBOLS.index("s")] += sign
            dims = tuple(dims)
            if dims == units.NO_DIM:
                return units.Unit(dims)
            named = units._named_dims().get(dims)
            if named:                                       # W·s -> J
                return units.Unit(dims, text=named[0])
            base = arg.text or units.dims_text(arg.dims)
            base = f"({base})" if any(c in base for c in "/·") else base
            return units.Unit(dims, text=f"{base}/s" if name == "deriv" else f"{base}·s")
        return arg if not arg.literal else units.DIMENSIONLESS


def deduce_unit(tree, input_units: dict, curves: dict | None = None) -> tuple:
    """(unité déduite ou « », remarques) de la formule."""
    analyser = _Analyser(input_units, curves)
    unit = analyser.visit(tree)
    if analyser.issues or unit is None:
        return "", analyser.issues + analyser.notes
    if unit.literal or unit.dimensionless:
        return "", analyser.notes
    return unit.text or units.dims_text(unit.dims), analyser.notes


# ================================================================ évaluation
def _base(curve: ComputedCurve, inputs: list, everything: list) -> tuple:
    """Base de temps : (abscisses, avertissements)."""
    pool = inputs or everything
    if not pool:
        raise FormulaError("aucun signal : il faut un graphique calibré")
    lo = max(s.t[0] for s in pool) if inputs else min(s.t[0] for s in pool)
    hi = min(s.t[-1] for s in pool) if inputs else max(s.t[-1] for s in pool)
    if hi <= lo:
        raise FormulaError("les signaux utilisés n'ont pas d'intervalle de temps commun")
    if curve.base == PERIOD:
        count = (hi - lo) / curve.period
        if count > MAX_POINTS:
            raise FormulaError(f"pas trop fin : {count:,.0f} points (au plus {MAX_POINTS:,})")
        return np.arange(lo, hi + curve.period / 2, curve.period), []
    finest = min(pool, key=lambda s: np.median(np.diff(s.t)) if len(s.t) > 1 else np.inf)
    t = finest.t[(finest.t >= lo) & (finest.t <= hi)]
    if len(t) < 2:
        t = np.linspace(lo, hi, 1000)
    return t, []


def _on_base(signal: Signal, t: np.ndarray, warnings: list) -> np.ndarray:
    """Signal interpolé sur la base de temps (nan hors de son intervalle)."""
    if signal.t.shape == t.shape and np.array_equal(signal.t, t):
        return signal.y
    steps = np.diff(signal.t)
    if len(steps) and len(t) > 1:
        if np.median(steps) > 1.5 * np.median(np.diff(t)):
            warnings.append(f"[{signal.name}] : échantillonnage plus lent que la base de "
                            "temps, valeurs interpolées")
        if steps.max() > 5 * np.median(steps):
            warnings.append(f"[{signal.name}] : trous (parties cachées) comblés par "
                            "interpolation")
    return np.interp(t, signal.t, signal.y, left=np.nan, right=np.nan)


def evaluate(curve: ComputedCurve, signals: dict, tables: CurveTables | None = None) -> Result:
    """
    Une voie calculée sur les signaux donnés (clé -> Signal) ; tables : courbes de
    composants pour curve([nom]; x).
    """
    result = Result(curve.name, color=curve.color)
    if not curve.formula.strip():
        result.error = "formule vide"
        return result
    try:
        tree = formules.parse(curve.formula)
        names, channels, calls = _curve_calls(tree)
        used = {}
        for ref in channels:
            signal = _find(signals, ref)
            if signal is None:
                known = ", ".join(f"[{k}]" for k in signals if ":" not in k) or "aucun"
                raise FormulaError(f"signal inconnu : [{ref}] (signaux : {known})")
            used[f"[{ref}]"] = signal
        for name in names:
            if name in TIME_NAMES:
                continue
            signal = _find(signals, name)
            if signal is None:
                raise FormulaError(f"nom inconnu : {name} (signaux entre crochets : [{name}])")
            used[name] = signal
        unique = list({id(s): s for s in used.values()}.values())
        t, warnings = _base(curve, unique, list({id(s): s for s in signals.values()}.values()))
        variables = {key: _on_base(signal, t, warnings) for key, signal in used.items()}
        for name in TIME_NAMES:
            variables[name] = t
        input_units = {k: s.unit for k, s in used.items()}
        tables_used = _curve_inputs(calls, tables, input_units, warnings)
        interpreter = SignalInterpreter(t, tables_used)
        interpreter.vars.update(variables)
        value = interpreter.visit(tree).value
        unit, notes = deduce_unit(tree, input_units, tables_used)
        result.unit = curve.unit.strip() or unit
        result.warnings = list(dict.fromkeys(warnings)) + [n for n in notes if "SI" in n]
        if np.ndim(value) == 0:
            result.value = float(value)
        else:
            y = np.asarray(value, float)
            if y.shape != t.shape:
                raise FormulaError(f"la formule donne {y.size} valeurs pour {t.size} instants")
            result.t, result.y = t, y
    except FormulaError as error:
        result.error = str(error)
    return result


def evaluate_all(curves: list, signals: dict, tables: CurveTables | None = None) -> list:
    """
    Voies calculées dans l'ordre : chacune peut utiliser les signaux et les voies
    calculées plus haut (par leur nom). Rend [Result].
    """
    available = dict(signals)
    out = []
    for curve in curves:
        if curve.name in signals:
            result = Result(curve.name, error=f"nom déjà pris par une courbe : {curve.name}")
        else:
            result = evaluate(curve, available, tables)
        out.append(result)
        if result.signal is not None:
            available[curve.name] = result.signal
    return out
