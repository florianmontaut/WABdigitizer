"""
Séance TektroWizard : dossier daté d'images d'oscilloscope et son index.json (heure,
origine « declenchement » / « manuelle », réglages lus en GPIB par capture).

    session = read_session(dossier)            # index seul, sans lire les images
    read_captures(session, entrées, progress)  # images lues dans WORKERS fils
    to_component(session, lues, choose, labels) # un projet pour la séance

Le projet range chaque capture dans un dossier de l'arborescence (Graph.folder) ; les
voies d'une capture partagent son image (écrite une fois dans le projet).
"""
from __future__ import annotations

import datetime
import json
import pathlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from . import scope

APPLICATION = "TektroWizard"
WORKERS = 4                 # numpy et scipy libèrent le verrou (voir pdfimport)
ORIGINS = {"declenchement": "décl.", "manuelle": "man."}   # abrégées (arborescence)


@dataclass
class SessionEntry:
    number: int                 # numéro de la capture (préfixe du fichier, sinon rang)
    path: pathlib.Path
    when: datetime.datetime | None = None
    origin: str = ""            # « declenchement », « manuelle »
    state: dict | None = None   # réglages GPIB (« oscilloscope »)

    @property
    def triggered(self) -> bool:
        return self.origin != "manuelle"

    @property
    def zoomed(self) -> bool | None:
        """Vue zoomée d'après les réglages ; None sans réglages."""
        if not self.state:
            return None
        zoom = self.state.get("zoom") or {}
        return str(zoom.get("state", "0")).upper() in ("1", "ON")

    @property
    def time_per_div(self) -> float | None:
        """Base de temps de la vue principale (réglages), s/div."""
        horizontal = (self.state or {}).get("horizontal") or {}
        value = horizontal.get("scale")
        return float(value) if value else None

    def channels(self) -> dict:
        """Voies affichées d'après les réglages : nom -> (étiquette, unité)."""
        out = {}
        for name, values in ((self.state or {}).get("channels") or {}).items():
            if values.get("displayed"):
                out[name] = (values.get("label") or "", values.get("unit") or "")
        return out


@dataclass
class Session:
    folder: pathlib.Path
    instrument: str = ""
    started: datetime.datetime | None = None
    entries: list = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.folder.name

    def channels(self) -> dict:
        """Voies affichées dans au moins une capture : nom -> (étiquette, unité)."""
        out = {}
        for entry in self.entries:
            for name, (label, unit) in entry.channels().items():
                old = out.get(name, ("", ""))
                out[name] = (old[0] or label, old[1] or unit)
        return dict(sorted(out.items()))


@dataclass
class ReadCapture:
    entry: SessionEntry
    capture: scope.ScopeCapture | None = None
    image: np.ndarray | None = None
    error: str = ""


def _date(text):
    try:
        return datetime.datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None


def is_session(folder) -> bool:
    try:
        return read_session(folder) is not None
    except ValueError:
        return False


def read_session(folder) -> Session:
    """Index d'une séance (images non lues). ValueError si ce n'en est pas une."""
    folder = pathlib.Path(folder)
    if folder.is_file():
        folder = folder.parent
    path = folder / "index.json"
    try:
        index = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise ValueError(f"{folder} : pas de index.json (séance TektroWizard)") from None
    except ValueError as error:
        raise ValueError(f"{path} illisible : {error}") from None
    if not isinstance(index, dict) or index.get("application") != APPLICATION:
        raise ValueError(f"{path} : pas une séance {APPLICATION}")
    session = Session(folder, str(index.get("appareil") or ""), _date(index.get("debut")))
    for rank, item in enumerate(index.get("captures") or [], 1):
        if not isinstance(item, dict) or not item.get("fichier"):
            continue
        name = str(item["fichier"])
        head = name.split("_", 1)[0]
        number = item.get("numero")
        if not isinstance(number, int):
            number = int(head) if head.isdigit() else rank
        state = item.get("oscilloscope")
        session.entries.append(SessionEntry(
            number, folder / name, _date(item.get("date")), str(item.get("origine") or ""),
            state if isinstance(state, dict) and state else None))
    return session


def read_image(path) -> np.ndarray:
    from PIL import Image
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def read_one(entry: SessionEntry) -> ReadCapture:
    """Une capture lue (erreur gardée, pas levée)."""
    try:
        image = read_image(entry.path)
    except OSError as error:
        return ReadCapture(entry, error=f"image illisible : {error}")
    try:
        return ReadCapture(entry, scope.read_capture(image, entry.state), image)
    except ValueError as error:
        return ReadCapture(entry, image=image, error=str(error))


def read_captures(entries, progress=None, cancel=None, workers: int = WORKERS) -> list:
    """
    Captures lues dans workers fils, dans l'ordre des entrées. progress(n_lues, total,
    lue) après chacune (dans le fil appelant) ; cancel() vrai : arrêt, lues seules rendues.
    """
    entries = list(entries)
    out = [None] * len(entries)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(read_one, entry) for entry in entries]
        done = 0
        for i, future in enumerate(futures):
            if cancel is not None and cancel():
                for rest in futures[i:]:
                    rest.cancel()
                break
            out[i] = future.result()
            done += 1
            if progress is not None:
                progress(done, len(entries), out[i])
    return [r for r in out if r is not None]


def folder_name(entry: SessionEntry, capture: scope.ScopeCapture | None) -> str:
    """« 0002 · 13:10:30 · man. · zoom 5 ms/div »."""
    parts = [f"{entry.number:04d}"]
    if entry.when is not None:
        parts.append(f"{entry.when:%H:%M:%S}")
    if entry.origin:
        parts.append(ORIGINS.get(entry.origin, entry.origin))
    if capture is not None and capture.time_per_div:
        view = "zoom " if capture.zoomed else ""
        parts.append(f"{view}{scope.time_text(capture.time_per_div)}/div")
    return " · ".join(parts)


def to_component(session: Session, captures, choose=None, labels=None,
                 name: str | None = None) -> tuple:
    """
    Captures lues (ReadCapture) -> (Component, avertissements) : un dossier par capture,
    graphiques « 0002 V_HT », courbe « V_HT » ; notes : un paragraphe par capture.
    Captures en erreur : signalées, écartées.
    """
    from .document import Component
    component = Component(name=name or f"Séance {session.name}")
    head = [f"Séance {APPLICATION} {session.name}"
            + (f" ({session.instrument})" if session.instrument else "") + "."]
    paragraphs, warnings = [], []
    for read in captures:
        entry = read.entry
        if read.capture is None:
            warnings.append(f"{entry.path.name} : {read.error}")
            paragraphs.append(f"[{entry.number:04d}] {entry.path.name} : non lue "
                              f"({read.error}).")
            continue
        graphs, found, lines = scope.capture_graphs(
            read.capture, read.image, entry.path.name, choose, labels,
            prefix=f"{entry.number:04d}", folder=folder_name(entry, read.capture))
        component.graphs += graphs
        warnings += [f"{entry.number:04d} : {w}" for w in found]
        paragraphs.append(f"[{entry.number:04d}] " + "\n".join(lines))
    component.notes = "\n\n".join(head + paragraphs)
    return component, warnings
