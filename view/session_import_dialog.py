# view/session_import_dialog.py
"""
Import d'une séance TektroWizard (dossier d'images d'oscilloscope et son index.json) :
captures à cocher (heure, origine, vue, base de temps, points à vérifier), voies communes
à la séance (cochées, nom modifiable), aperçu de la capture choisie avec ses tracés lus.

Les captures sont lues en arrière-plan (SessionReader : scope_session.read_captures dans
plusieurs fils) ; la liste se remplit au fil de la lecture, « Importer » attend la fin.
Résultat : choice() -> arguments de MainController.import_session (captures déjà lues).
"""
import threading

from PyQt6 import QtCore, QtGui, QtWidgets

from model import scope, scope_session
from .scope_import_dialog import draw_capture

CAPTURE_HEADERS = ["", "N°", "Heure", "Origine", "Vue", "Base de temps", "À vérifier"]
CHECK, NUMBER, TIME, ORIGIN, VIEW, BASE, STATE = range(7)
CHANNEL_HEADERS = ["", "Voie", "Nom", "Unité"]
NAME = 2
ORIGIN_TEXT = {"declenchement": "déclenchement", "manuelle": "manuelle"}
FIXED = QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable
Checked, Unchecked = QtCore.Qt.CheckState.Checked, QtCore.Qt.CheckState.Unchecked


class SessionReader(QtCore.QThread):
    """Lecture des captures hors du fil de l'interface ; une capture lue -> read(rang, lue)."""

    read = QtCore.pyqtSignal(int, object)

    def __init__(self, entries, parent=None):
        super().__init__(parent)
        self.entries = list(entries)
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        scope_session.read_captures(
            self.entries, lambda n, _total, capture: self.read.emit(n - 1, capture),
            self._cancel.is_set)


class SessionImportDialog(QtWidgets.QDialog):

    def __init__(self, session, parent=None):
        """session : model.scope_session.Session (index lu, images pas encore)."""
        super().__init__(parent)
        self.setWindowTitle("Importer une séance d'oscilloscope")
        self.resize(1300, 760)
        self.session = session
        self.entries = list(session.entries)
        self.results = [None] * len(self.entries)      # ReadCapture par rang
        summary = QtWidgets.QLabel(
            f"<b>Séance {session.name}</b>"
            + (f" — {session.instrument}" if session.instrument else "")
            + f" : {len(self.entries)} capture(s). Les captures cochées forment un "
            "nouveau projet : un dossier par capture, un graphique par voie.")
        summary.setWordWrap(True)

        # ---- captures
        table = QtWidgets.QTableWidget(len(self.entries), len(CAPTURE_HEADERS))
        table.setHorizontalHeaderLabels(CAPTURE_HEADERS)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().hide()
        for row, entry in enumerate(self.entries):
            check = QtWidgets.QTableWidgetItem()
            check.setFlags(FIXED | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Checked)
            table.setItem(row, CHECK, check)
            zoomed = entry.zoomed
            base = entry.time_per_div
            cells = {NUMBER: f"{entry.number:04d}",
                     TIME: f"{entry.when:%H:%M:%S}" if entry.when else "",
                     ORIGIN: ORIGIN_TEXT.get(entry.origin, entry.origin),
                     VIEW: "" if zoomed is None else ("zoom" if zoomed else "simple"),
                     BASE: f"{scope.time_text(base)}/div" if base else "",
                     STATE: "lecture..."}
            for col, text in cells.items():
                cell = QtWidgets.QTableWidgetItem(text)
                cell.setFlags(FIXED)
                table.setItem(row, col, cell)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(STATE, QtWidgets.QHeaderView.ResizeMode.Stretch)
        table.currentCellChanged.connect(self._show)
        table.itemChanged.connect(self._update_button)
        self.captures = table
        buttons_row = QtWidgets.QHBoxLayout()
        for text, slot in (("Toutes", self.check_all), ("Aucune", self.check_none),
                           ("Déclenchements seuls", self.check_triggered)):
            button = QtWidgets.QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            buttons_row.addWidget(button)
        buttons_row.addStretch(1)

        # ---- voies communes
        channels = session.channels()
        self.channel_names = list(channels)
        ctable = QtWidgets.QTableWidget(len(channels), len(CHANNEL_HEADERS))
        ctable.setHorizontalHeaderLabels(CHANNEL_HEADERS)
        ctable.verticalHeader().hide()
        editable = FIXED | QtCore.Qt.ItemFlag.ItemIsEditable
        for row, (name, (label, unit)) in enumerate(channels.items()):
            check = QtWidgets.QTableWidgetItem()
            check.setFlags(FIXED | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Checked)
            ctable.setItem(row, 0, check)
            for col, text, flags in ((1, name, FIXED), (NAME, label or name, editable),
                                     (3, unit, FIXED)):
                cell = QtWidgets.QTableWidgetItem(text)
                cell.setFlags(flags)
                if col == 1 and name in scope.CHANNEL_COLORS:
                    cell.setForeground(QtGui.QColor(*scope.CHANNEL_COLORS[name]))
                ctable.setItem(row, col, cell)
        cheader = ctable.horizontalHeader()
        cheader.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        cheader.setSectionResizeMode(NAME, QtWidgets.QHeaderView.ResizeMode.Stretch)
        ctable.setMaximumHeight(36 + 30 * max(len(channels), 1))
        ctable.itemChanged.connect(self._update_button)
        self.channels = ctable
        if not channels:
            ctable.setToolTip("Voies inconnues (séance sans réglages) : toutes celles lues "
                              "sur les captures sont importées")

        left = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QtWidgets.QLabel("<b>Captures</b>"))
        lay.addWidget(table, 1)
        lay.addLayout(buttons_row)
        lay.addWidget(QtWidgets.QLabel("<b>Voies</b> (communes à la séance)"))
        lay.addWidget(ctable)

        # ---- aperçu
        self.preview = QtWidgets.QLabel("Lecture de la capture...")
        self.preview.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(480, 340)
        self.details = QtWidgets.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(170)
        right = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(right)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.preview, 1)
        lay.addWidget(self.details)
        split = QtWidgets.QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        split.setSizes([600, 700])              # colonnes des captures visibles

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, max(len(self.entries), 1))
        self.progress.setFormat("Lecture des captures : %v / %m")
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok
                                             | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Importer")
        self.ok.setAutoDefault(False)
        self.ok.setDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(self.progress, 1)
        bottom.addWidget(buttons)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(summary)
        layout.addWidget(split, 1)
        layout.addLayout(bottom)
        if self.entries:
            table.selectRow(0)
        self._update_button()

        self.reader = SessionReader(self.entries, self)
        self.reader.read.connect(self._on_read)
        self.reader.finished.connect(self._on_finished)
        self.reader.start()

    # ------------------------------------------------------------ lecture
    @property
    def reading(self) -> bool:
        return any(r is None for r in self.results)

    def _on_read(self, row: int, read):
        if not 0 <= row < len(self.results):
            return
        self.results[row] = read
        self.progress.setValue(sum(r is not None for r in self.results))
        table = self.captures
        table.blockSignals(True)
        if read.capture is None:
            table.item(row, STATE).setText(f"non lue : {read.error}")
            table.item(row, STATE).setForeground(QtGui.QColor("#C62828"))
            table.item(row, CHECK).setCheckState(Unchecked)
        else:
            capture = read.capture
            table.item(row, VIEW).setText("zoom" if capture.zoomed else "simple")
            if capture.time_per_div:
                table.item(row, BASE).setText(f"{scope.time_text(capture.time_per_div)}/div")
            warnings = list(capture.warnings) + [w for ch in capture.channels
                                                 for w in ch.warnings]
            state = table.item(row, STATE)
            state.setText(str(len(warnings)) if warnings else "")
            state.setToolTip("\n".join(warnings))
        table.blockSignals(False)
        if read.capture is not None:
            self._fill_units(read.capture)
        if row == table.currentRow():
            self._show(row)
        self._update_button()

    def _fill_units(self, capture):
        """Unité absente des réglages (séances anciennes) : celle lue à l'écran."""
        units = {ch.name: ch.unit for ch in capture.channels if ch.unit}
        self.channels.blockSignals(True)
        for row, name in enumerate(self.channel_names):
            cell = self.channels.item(row, 3)
            if not cell.text() and units.get(name):
                cell.setText(units[name])
                cell.setToolTip("Unité lue à l'écran (absente des réglages GPIB)")
        self.channels.blockSignals(False)

    def _on_finished(self):
        self.progress.setFormat("%m capture(s) lue(s)")
        self._update_button()

    def wait_read(self, timeout_ms: int = 60000) -> bool:
        """Tests : attend la fin de la lecture (signaux traités)."""
        deadline = QtCore.QDeadlineTimer(timeout_ms)
        while self.reading and not deadline.hasExpired():
            QtWidgets.QApplication.processEvents(
                QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 50)
            self.reader.wait(20)
        QtWidgets.QApplication.processEvents()
        return not self.reading

    # ------------------------------------------------------------ choix
    def check_all(self):
        self._check(lambda entry, read: read is None or read.capture is not None)

    def check_none(self):
        self._check(lambda entry, read: False)

    def check_triggered(self):
        self._check(lambda entry, read: entry.triggered
                    and (read is None or read.capture is not None))

    def _check(self, keep):
        for row, entry in enumerate(self.entries):
            self.captures.item(row, CHECK).setCheckState(
                Checked if keep(entry, self.results[row]) else Unchecked)

    def numbers(self) -> set:
        return {e.number for row, e in enumerate(self.entries)
                if self.captures.item(row, CHECK).checkState() == Checked}

    def selected_channels(self) -> set | None:
        """Voies cochées ; None si la séance n'en connaît pas (toutes)."""
        if not self.channel_names:
            return None
        return {name for row, name in enumerate(self.channel_names)
                if self.channels.item(row, 0).checkState() == Checked}

    def labels(self) -> dict:
        return {name: self.channels.item(row, NAME).text().strip() or name
                for row, name in enumerate(self.channel_names)}

    def read_captures(self) -> list:
        """Captures cochées, lues (dans l'ordre de la séance)."""
        chosen = self.numbers()
        return [r for r, e in zip(self.results, self.entries)
                if r is not None and e.number in chosen]

    def choice(self) -> dict:
        """Arguments de MainController.import_session."""
        return {"numbers": self.numbers(), "choose": self.selected_channels(),
                "labels": self.labels(), "read": self.read_captures()}

    def _update_button(self, *_):
        channels = self.selected_channels()
        count = len(self.numbers())
        if self.reading:
            self.ok.setEnabled(False)
            self.ok.setText("Importer (lecture...)")
            return
        self.ok.setText(f"Importer {count} capture(s)")
        self.ok.setEnabled(count > 0 and (channels is None or bool(channels)))

    # ------------------------------------------------------------ aperçu
    def _show(self, row, *_):
        read = self.results[row] if 0 <= row < len(self.results) else None
        if read is None or read.capture is None:
            self.preview.setPixmap(QtGui.QPixmap())
            self.preview.setText("Lecture de la capture..." if read is None
                                 else f"Capture non lue : {read.error}")
            self.details.setPlainText("")
            return
        capture = read.capture
        pixmap = draw_capture(capture, read.image)
        self.preview.setPixmap(pixmap.scaled(
            self.preview.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation))
        entry = read.entry
        lines = [f"{entry.path.name} : {scope_session.folder_name(entry, capture)}"]
        if capture.zoom_window:
            lines.append(f"Vue zoomée de {scope.time_text(capture.zoom_window[0])} à "
                         f"{scope.time_text(capture.zoom_window[1])}")
        for ch in capture.channels:
            lines.append(f"{ch.label or ch.name} : {len(ch.pixels)} points")
            lines += [f"  - {w}" for w in ch.warnings]
        if capture.warnings:
            lines += ["Capture :"] + [f"  - {w}" for w in capture.warnings]
        self.details.setPlainText("\n".join(lines))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._show(self.captures.currentRow())

    # ------------------------------------------------------------ fin
    def done(self, result):
        self.reader.cancel()
        self.reader.wait()
        super().done(result)
