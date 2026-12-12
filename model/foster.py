# model/foster.py
"""
Modèle thermique de Foster ajusté sur une impédance thermique Zth(t) numérisée :

    Zth(t) = Σ R_k · (1 − exp(−t / τ_k)),   R_k ≥ 0

Les constantes de temps τ_k sont imposées sur une grille logarithmique dense couvrant la
plage relevée (une demi-décade de marge de chaque côté) ; seules les résistances sont
cherchées, par moindres carrés non négatifs (scipy nnls) : problème linéaire, sans point
de départ ni minimum local, robuste au bruit d'une courbe numérisée. Écart relatif
(pondération 1/Zth) : la courbe couvre plusieurs décades, chacune compte.

La solution NNLS est creuse, en grappes de τ voisins : chaque grappe est fondue en un
terme (τ moyen en log, pondéré par R), puis deux termes voisins sont fondus jusqu'à
`terms` termes au plus, en choisissant chaque fois la fusion qui dégrade le moins la
courbe (R recalculés par NNLS). Enfin τ et R sont affinés ensemble (moindres carrés
bornés, R ≥ 0, τ dans la grille) en partant de là ; gardé seulement s'il fait mieux.

Choix de la courbe (`single_pulse`) : la courbe « impulsion unique » d'un graphique
Zth ; les courbes à rapport cyclique (D = 0,5, « 0.2 ») ne servent pas.
"""
from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares, nnls

PER_DECADE = 12          # τ de la grille par décade
MARGIN = 0.5             # décades ajoutées de chaque côté de la plage relevée
DEFAULT_TERMS = 4
SINGLE_WORDS = ("single", "einzel", "unique", "einmal")    # D = 0 : par sa valeur
DUTY_KEYS = ("d", "duty", "dutycycle", "δ", "dc")


class FosterError(ValueError):
    """Courbe inutilisable : message affichable tel quel."""


@dataclass
class FosterFit:
    r: np.ndarray            # K/W
    tau: np.ndarray          # s
    rmse: float              # K/W
    max_relative_error: float

    def __call__(self, t):
        t = np.asarray(t, float)
        return np.sum(self.r * (1 - np.exp(-t[..., None] / self.tau)), axis=-1)

    @property
    def rth(self) -> float:
        return float(self.r.sum())

    def text(self) -> str:
        """Lignes « R tau » (K/W, s) du champ « Modèle thermique Foster »."""
        return "\n".join(f"{r:.6g}\t{tau:.6g}" for r, tau in zip(self.r, self.tau))


def _matrix(t, tau):
    return 1 - np.exp(-t[:, None] / tau[None, :])


def _solve(t, z, tau, weights):
    r, _ = nnls(_matrix(t, tau) * weights[:, None], z * weights)
    return r


def _cost(t, z, tau, r, weights) -> float:
    return float(np.sum(((_matrix(t, tau) @ r - z) * weights) ** 2))


def _significant(tau, r):
    keep = r > 1e-3 * max(r.sum(), 1e-300)        # < 0,1 % de Rth : négligeable
    return tau[keep], r[keep]


def _polish(t, z, tau, r, weights, bounds):
    """τ (en log) et R affinés ensemble, R ≥ 0, τ dans les bornes de la grille."""
    n = len(tau)
    start = np.r_[np.log10(tau), r]
    lower = np.r_[np.full(n, bounds[0]), np.zeros(n)]
    upper = np.r_[np.full(n, bounds[1]), np.full(n, np.inf)]
    start = np.clip(start, lower, np.where(np.isfinite(upper), upper, start + 1))

    def residual(x):
        return (_matrix(t, 10 ** x[:n]) @ x[n:] - z) * weights
    try:
        result = least_squares(residual, start, bounds=(lower, upper), x_scale="jac")
    except ValueError:
        return tau, r
    new_tau, new_r = 10 ** result.x[:n], result.x[n:]
    if _cost(t, z, new_tau, new_r, weights) < _cost(t, z, tau, r, weights):
        order = np.argsort(new_tau)
        return new_tau[order], new_r[order]
    return tau, r


def _merge(tau, r, groups):
    """Un τ par groupe d'indices : moyenne des log τ pondérée par R."""
    out = []
    for group in groups:
        w = r[group]
        logs = np.log10(tau[group])
        out.append(10 ** (np.average(logs, weights=w) if w.sum() > 0 else logs.mean()))
    return np.array(out)


def fit(t, z, terms: int = DEFAULT_TERMS, per_decade: int = PER_DECADE) -> FosterFit:
    """
    Modèle de Foster de terms termes au plus sur Zth(t) (t en s, Zth en K/W ; points de
    t > 0 et Zth > 0 seulement).
    """
    t, z = np.asarray(t, float), np.asarray(z, float)
    keep = np.isfinite(t) & np.isfinite(z) & (t > 0) & (z > 0)
    t, z = t[keep], z[keep]
    order = np.argsort(t)
    t, z = t[order], z[order]
    if len(t) < 3:
        raise FosterError("au moins 3 points de t > 0 et Zth > 0 sont nécessaires")
    if terms < 1:
        raise FosterError("au moins 1 terme")
    lo, hi = np.log10(t[0]) - MARGIN, np.log10(t[-1]) + MARGIN
    tau = np.logspace(lo, hi, max(2, int(np.ceil((hi - lo) * per_decade)) + 1))
    weights = 1 / z
    r = _solve(t, z, tau, weights)
    # grappes de τ voisins (indices consécutifs de R > 0) -> un terme chacune
    active = np.flatnonzero(r > 1e-12 * r.max()) if r.max() > 0 else np.array([], int)
    if not len(active):
        raise FosterError("aucun terme positif : la courbe ne ressemble pas à une Zth")
    groups = np.split(active, np.flatnonzero(np.diff(active) > 1) + 1)
    tau = _merge(tau, r, groups)
    r = _solve(t, z, tau, weights)
    tau, r = _significant(tau, r)
    while len(tau) > terms:
        best = None
        for k in range(len(tau) - 1):                       # fusion la moins coûteuse
            merged = _merge(tau, r, [np.array([k, k + 1])])[0]
            trial = np.r_[tau[:k], merged, tau[k + 2:]]
            trial_r = _solve(t, z, trial, weights)
            cost = _cost(t, z, trial, trial_r, weights)
            if best is None or cost < best[0]:
                best = (cost, trial, trial_r)
        tau, r = _significant(best[1], best[2])
    tau, r = _significant(*_polish(t, z, tau, r, weights, (lo, hi)))
    model = FosterFit(r, tau, 0.0, 0.0)
    error = model(t) - z
    model.rmse = float(np.sqrt(np.mean(error ** 2)))
    model.max_relative_error = float(np.max(np.abs(error) / z))
    return model


def formula(count: int) -> str:
    """« R1*(1 - exp(-x/tau1)) + ... » : modèle ajusté affichable (model.fit)."""
    return " + ".join(f"R{k}*(1 - exp(-x/tau{k}))" for k in range(1, count + 1))


# ================================================================ courbe à ajuster
def single_pulse(graph):
    """
    Courbe « impulsion unique » d'un graphique Zth (Dataset) : celle nommée ainsi
    (single pulse, D = 0), sinon, hors courbes à rapport cyclique, la plus basse (une
    impulsion unique chauffe moins qu'un train d'impulsions). FosterError sinon.
    """
    from . import parameters
    usable = [d for d in graph.datasets if len(d) >= 3]
    named = [d for d in usable
             if any(w in f"{d.name} {d.condition}".lower() for w in SINGLE_WORDS)]
    if named:
        return named[0]
    candidates = []
    for dataset in usable:
        found = parameters.of(graph, dataset)
        duty = next((v for k, (_, v) in found.items() if k in DUTY_KEYS), None)
        if duty is None:
            name = dataset.name.strip().replace(",", ".")
            try:
                duty = float(name) if 0 < float(name) < 1 else None   # « 0.5 », « 0,2 »
            except ValueError:
                duty = None
        if duty is None or duty == 0:
            candidates.append(dataset)
    if not candidates:
        raise FosterError(f"« {graph.name} » : pas de courbe à impulsion unique (les "
                          "courbes à rapport cyclique ne servent pas)")
    if len(candidates) == 1 or graph.calibration is None:
        return candidates[0]

    def level(dataset):
        data = dataset.data(graph.calibration)
        data = data[np.isfinite(data).all(axis=1) & (data[:, 1] > 0)]
        return float(np.median(np.log10(data[:, 1]))) if len(data) else np.inf
    return min(candidates, key=level)
