# model/parameters.py
"""
Paramètres déclarés d'un graphique : les grandeurs dont dépendent ses courbes en plus de
x (VGS, Tj, VDS...). Un graphique déclare chaque paramètre une fois (symbole, unité) ;
une valeur donnée vaut pour toutes ses courbes (« Tj = 25 °C »), sinon le paramètre est
variable et chaque courbe a sa valeur (Dataset.values, clé = parameter_key).

Un symbole est comparé sans casse ni indices (VGS = V_GS = Vgs ; Tvj = Tj) : deux
déclarations de même clé sont signalées (`problems`). Un graphique déclaré (un paramètre
au moins, ou une déclaration touchée : Graph.declared) ne dit que ce qu'il déclare ; un
graphique jamais déclaré (ancien projet) garde la lecture des conditions et des noms
(« VGS = 10 V »), ce que propose `infer` en déclaration. Une plage (« VGS = -5 to
18 V ») n'est pas une valeur.
"""
import re
from dataclasses import dataclass

from formules import units

# « VGE = 15 V », « Tvj=150°C », « IC = 100 mA » : symbole, nombre, unité
PAIR = re.compile(r"([A-Za-z][\w()]*)\s*=\s*([-+−]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?)\s*"
                  r"([a-zA-Zµ°Ω]*)")
SYMBOL_ALIASES = {"tvj": "tj", "tvjop": "tj", "tjop": "tj"}
# tension de commutation (export PLECS) : VCE, VDS, VCC, VDD, VR, VKA, VDC, Vbus
# « -5 to 18 V », « −5 … 18 V » : plage, pas une valeur
RANGE_WORDS = {"to", "bis", "à", "until"}
# « -2 V », « 25 °C » : nombre et unité sans symbole (nom de courbe d'un réseau)
RANGE = re.compile(r"[-+−]?\d+(?:[.,]\d+)?\s*(?:to|bis|à|until|…|\.\.\.?)\s*"
                   r"[-+−]?\d+(?:[.,]\d+)?\s*[a-zA-Zµ°Ω]*")
BARE = re.compile(r"(?<![\w.=])([-+−]?\d+(?:[.,]\d+)?)\s*([a-zA-Zµ°Ω]+)(?!\w)")
VOLTAGE_SYMBOL = re.compile(r"^v(ce|ds|cc|dd|r|ka|dc|bus)$", re.IGNORECASE)


def parameter_key(symbol: str) -> str:
    """Symbole comparable : sans casse, sans indices (V_GE = VGE = Vge), Tvj = Tj."""
    key = re.sub(r"[\s_()]", "", symbol).casefold()
    return SYMBOL_ALIASES.get(key, key)


def unit_scale(unit: str) -> float:
    """Facteur vers le SI (1 pour une unité vide ou inconnue)."""
    if not unit:
        return 1.0
    try:
        return units.parse_unit(unit).scale
    except (units.UnitError, ValueError):
        return 1.0


def format_number(value: float) -> str:
    return f"{value:.6g}"


def label(symbol: str, value: float, unit: str = "") -> str:
    """« VGS = 10 V »."""
    return f"{symbol} = {format_number(value)}" + (f" {unit}" if unit else "")


@dataclass
class Parameter:
    symbol: str = ""
    unit: str = ""
    value: float | None = None      # dans l'unité ; None : variable (valeur par courbe)

    @property
    def key(self) -> str:
        return parameter_key(self.symbol)

    @property
    def fixed(self) -> bool:
        return self.value is not None

    def heading(self) -> str:
        """« VGS (V) »."""
        return f"{self.symbol} ({self.unit})" if self.unit else self.symbol

    def to_dict(self) -> dict:
        return {"symbol": self.symbol, "unit": self.unit, "value": self.value}

    @classmethod
    def from_dict(cls, data: dict) -> "Parameter":
        value = data.get("value")
        return cls(symbol=str(data.get("symbol", "")), unit=str(data.get("unit", "")),
                   value=None if value is None else float(value))


# ================================================================ lecture
def pairs(text: str) -> list:
    """[(symbole, nombre, unité)] de « symbole = nombre unité », plages écartées."""
    out = []
    text = (text or "").replace("\u2126", "Ω")             # signe ohm -> oméga
    for match in PAIR.finditer(text):
        symbol, number, unit = match.groups()
        rest = text[match.end():].lstrip()
        if unit.lower() in RANGE_WORDS or rest.startswith(("…", "...", "..")):
            continue
        out.append((symbol, number, unit))
    return out


def is_declared(graph) -> bool:
    """Le graphique dit lui-même ses paramètres (sinon : conditions et noms lus)."""
    return bool(getattr(graph, "declared", False) or getattr(graph, "parameters", ()))


def text_parameters(*texts) -> dict:
    """
    Paramètres écrits dans des textes (condition, nom) : clé -> (texte, valeur SI) ; le
    premier texte qui donne une clé l'emporte. Préfixe appliqué : 100 mA -> 0,1.
    """
    out = {}
    for text in texts:
        for symbol, number, unit in pairs(text):
            value = float(number.replace("−", "-").replace(",", ".")) * unit_scale(unit)
            text_ = f"{symbol} = {number}" + (f" {unit}" if unit else "")
            out.setdefault(parameter_key(symbol), (text_, value))
    return out


def declared(graph, dataset) -> list:
    """[(symbole, unité, valeur)] des paramètres déclarés connus pour cette courbe."""
    out = []
    for parameter in getattr(graph, "parameters", ()):
        if not parameter.symbol.strip():
            continue
        value = parameter.value if parameter.fixed else dataset.values.get(parameter.key)
        if value is not None:
            out.append((parameter.symbol.strip(), parameter.unit.strip(), float(value)))
    return out


def resolve(declared_, *texts) -> dict:
    """
    Paramètres d'une courbe : clé -> (texte, valeur SI). Les valeurs déclarées d'abord,
    puis ce que disent les textes (condition, nom) pour les clés non déclarées.
    """
    out = {}
    for symbol, unit, value in declared_ or ():
        out.setdefault(parameter_key(symbol), (label(symbol, value, unit),
                                               value * unit_scale(unit)))
    for key, item in text_parameters(*texts).items():
        out.setdefault(key, item)
    return out


def of(graph, dataset) -> dict:
    """Paramètres d'une courbe : déclarés ; graphique jamais déclaré : condition et nom."""
    if is_declared(graph):
        return resolve(declared(graph, dataset))
    return resolve((), dataset.condition, dataset.name)


# ================================================================ contrôles
def problems(graph) -> list:
    """Déclarations douteuses : symbole vide, même grandeur deux fois, unité inconnue."""
    out, seen = [], {}
    for parameter in graph.parameters:
        symbol = parameter.symbol.strip()
        if not symbol:
            out.append("paramètre sans symbole")
            continue
        if parameter.key in seen:
            out.append(f"« {seen[parameter.key]} » et « {symbol} » désignent le même "
                       "paramètre")
        seen.setdefault(parameter.key, symbol)
        if parameter.unit.strip():
            try:
                units.parse_unit(parameter.unit.strip())
            except (units.UnitError, ValueError):
                out.append(f"{symbol} : unité « {parameter.unit} » non reconnue")
    for parameter in graph.parameters:
        if parameter.symbol.strip() and not parameter.fixed:
            missing = [d.name for d in graph.datasets if parameter.key not in d.values]
            if missing:
                out.append(f"{parameter.symbol} : valeur manquante pour "
                           + ", ".join(f"« {m} »" for m in missing[:4])
                           + (" ..." if len(missing) > 4 else ""))
    return out


# ================================================================ déclaration proposée
def infer(graph, replace: bool = False) -> list:
    """
    Déclaration lue dans les conditions et les noms des courbes : un paramètre par
    symbole (orthographe et unité de sa première apparition), valeur fixe s'il est le même
    pour toutes les courbes, sinon variable avec la valeur de chaque courbe. Les
    paramètres déjà déclarés sont gardés (replace : déclaration refaite). Renvoie les
    paramètres ajoutés.
    """
    graph.declared = True
    if replace:
        graph.parameters = []
        for dataset in graph.datasets:
            dataset.values = {}
    known = {p.key for p in graph.parameters}
    found = {}                                  # clé -> (symbole, unité, {courbe: SI})
    for i, dataset in enumerate(graph.datasets):
        for symbol, number, unit in pairs(", ".join((dataset.condition, dataset.name))):
            key = parameter_key(symbol)
            if key in known:
                continue
            value = float(number.replace("−", "-").replace(",", ".")) * unit_scale(unit)
            entry = found.setdefault(key, (symbol, unit, {}))
            entry[2].setdefault(i, value)
    added = []
    for key, (symbol, unit, values) in found.items():
        scale = unit_scale(unit)
        distinct = {round(v, 12) for v in values.values()}
        if len(values) == len(graph.datasets) and len(distinct) == 1:
            parameter = Parameter(symbol, unit, _clean(next(iter(values.values())) / scale))
        else:
            parameter = Parameter(symbol, unit)
            for i, value in values.items():
                graph.datasets[i].values[key] = _clean(value / scale)
        graph.parameters.append(parameter)
        added.append(parameter)
    fill_from_names(graph)
    return added


def _dims(unit: str):
    try:
        return units.parse_unit(unit).dims if unit.strip() else None
    except (units.UnitError, ValueError):
        return None


def bare_values(text: str) -> list:
    """[(valeur SI, dimensions)] des « -2 V » d'un texte, hors « symbole = valeur »."""
    text = RANGE.sub(" ", (text or "").replace("\u2126", "Ω"))
    text = PAIR.sub(" ", text)
    out = []
    for number, unit in BARE.findall(text):
        rest_unit = unit.lower()
        if rest_unit in RANGE_WORDS:
            continue
        dims = _dims(unit)
        if dims is None:
            continue
        out.append((float(number.replace("−", "-").replace(",", ".")) * unit_scale(unit), dims))
    return out


def fill_from_names(graph) -> int:
    """
    Valeurs manquantes d'un paramètre variable lues dans le nom (puis la condition) des
    courbes quand il est le seul paramètre variable de sa dimension : « -2 V » -> VGS =
    -2 V. Une valeur déjà donnée n'est jamais remplacée ; plusieurs nombres de cette
    dimension dans un texte : ambigu, rien. Renvoie le nombre de valeurs remplies.
    """
    variable = [p for p in graph.parameters if not p.fixed and p.key and _dims(p.unit)]
    count = 0
    for parameter in variable:
        dims = _dims(parameter.unit)
        if sum(_dims(p.unit) == dims for p in variable) > 1:
            continue
        scale = unit_scale(parameter.unit)
        for dataset in graph.datasets:
            if parameter.key in dataset.values:
                continue
            for text in (dataset.name, dataset.condition):
                found = {round(v, 12) for v, d in bare_values(text) if d == dims}
                if len(found) == 1:
                    dataset.values[parameter.key] = _clean(found.pop() / scale)
                    count += 1
                    break
                if found:
                    break
    return count


def _clean(value: float) -> float:
    """10.000000000000002 -> 10.0 (après un changement d'échelle)."""
    return float(f"{value:.12g}")


# ================================================================ export PLECS
def temperature(graph, dataset) -> float | None:
    """Température de jonction déclarée (°C) : Tj, sinon un autre T en °C / K."""
    candidates = [(symbol, unit, value) for symbol, unit, value in declared(graph, dataset)
                  if parameter_key(symbol).startswith("t")]
    candidates.sort(key=lambda c: parameter_key(c[0]) != "tj")
    for symbol, unit, value in candidates:
        if unit in ("°C", "degC", "") or unit.endswith("C"):
            return value
        if unit == "K":
            return value - 273.15
    return None


def voltage(graph, dataset) -> float | None:
    """Tension de commutation déclarée (V) : VCE, VDS, VCC, VDD, VR, VKA, VDC, Vbus."""
    for symbol, unit, value in declared(graph, dataset):
        if VOLTAGE_SYMBOL.match(parameter_key(symbol)):
            return value * unit_scale(unit or "V")
    return None


# ================================================================ libellés
def variable_labels(graph, dataset) -> list:
    """« VGS = 10 V » de chaque paramètre variable du graphique ; « VGS = ? » sans valeur."""
    out, seen = [], set()
    for parameter in getattr(graph, "parameters", ()):
        key, symbol = parameter.key, parameter.symbol.strip()
        if parameter.fixed or not key or key in seen:
            continue
        seen.add(key)
        value = dataset.values.get(key)
        out.append(f"{symbol} = ?" if value is None
                   else label(symbol, value, parameter.unit.strip()))
    return out


def curve_label(name: str, labels) -> str:
    """
    « Courbe 1 · VGS = 10 V » : nom puis valeurs des paramètres variables, sauf celles
    que le nom dit déjà (« VGS = 10 V » nommée ainsi par l'import PDF).
    """
    in_name = text_parameters(name)
    parts = [name]
    for text in labels:
        own = text_parameters(text)
        if own and all(k in in_name and abs(in_name[k][1] - v) <= 1e-9 * max(abs(v), 1e-30)
                       for k, (_, v) in own.items()):
            continue
        parts.append(text)
    return " · ".join(p for p in parts if p)


def label_of(graph, dataset) -> str:
    """
    Libellé d'une courbe dans l'arborescence, la légende, les exports. Graphique sans
    paramètre déclaré (ancien projet) : « nom (condition) », seule information connue.
    """
    if not is_declared(graph):
        return legacy_label(dataset.name, dataset.condition)
    return curve_label(dataset.name, variable_labels(graph, dataset))


def legacy_label(name: str, condition: str) -> str:
    return f"{name} ({condition})" if condition else name


def incomplete(graph, dataset) -> bool:
    """Un paramètre variable du graphique sans valeur pour cette courbe."""
    return any(not p.fixed and p.key and p.key not in dataset.values
               for p in getattr(graph, "parameters", ()))
