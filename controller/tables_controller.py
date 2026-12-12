# controller/tables_controller.py
"""
Contrôleur de la fenêtre « Fonctions tabulées » : fonctions du composant ouvert
(Component.tables, recettes tables.TableDef enregistrées dans le projet, hors de la pile
d'annulation comme les autres propriétés), reconstruites depuis les courbes à chaque
modification ; coupe tracée (une courbe par valeur du premier paramètre, aux valeurs
choisies des autres) et table de ses valeurs, colorées selon leur origine.
"""
import numpy as np
import pyqtgraph as pg
import pyqtgraph.parametertree as ptree
from PyQt6 import QtCore, QtGui, QtWidgets

from model import tables
from model.tables import BLENDED, EMPTY, EXTENDED, MEASURED, ORIGINS, TableDef, TableError
from view import zoom

ROLE = QtCore.Qt.ItemDataRole.UserRole + 1
COLORS = ("#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#8c564b",
          "#e377c2", "#7f7f7f", "#bcbd22")
CELL_COLORS = {BLENDED: "#cfe2ff", EXTENDED: "#ffe1a8", EMPTY: "#d9d9d9"}
GROUP = "Fonction"
GRAPHS = "Graphiques sources"
AUTO_RANGE = "Plage de x relevée"


def _number(value: float) -> str:
    return "" if not np.isfinite(value) else f"{value:.4g}"


class TablesController(QtCore.QObject):

    def __init__(self, view, options: dict, host):
        """
        host : référence faible (weakref.ref) vers le contrôleur principal, qui donne le
        composant ouvert (component), le graphique choisi (graph), set_dirty() et
        _editable().
        """
        super().__init__()
        self.view = view
        self.options = options
        self.host = host
        self.built = []             # Table ou TableError, dans l'ordre des fonctions
        self.current = -1
        self.slice = {}             # indice d'axe (>= 2) -> indice de valeur
        self._loading = False
        self._combos = {}           # indice d'axe -> liste de la coupe
        self.root = ptree.Parameter.create(name=GROUP, type="group")
        view.tree.setParameters(self.root, showTop=True)
        self.root.sigTreeStateChanged.connect(self._tree_changed)
        view.actionAdd.triggered.connect(self.add_function)
        view.actionRemove.triggered.connect(self.remove_function)
        view.actionRefresh.triggered.connect(self.reload)
        view.actionCopy.triggered.connect(self.copy_table)
        view.functions.currentRowChanged.connect(self._function_chosen)
        view.legend_label.setText("  ".join(
            f'<span style="background:{CELL_COLORS.get(code, "transparent")}">&nbsp;'
            f'{name}&nbsp;</span>' for code, name in ORIGINS.items()))
        self.reload()

    # ============================================================ composant
    @property
    def component(self):
        host = self.host()
        return None if host is None else host.component

    @property
    def defs(self) -> list:
        component = self.component
        return [] if component is None else component.tables

    @property
    def table(self):
        """Table de la fonction choisie, ou None (aucune, ou construction impossible)."""
        if 0 <= self.current < len(self.built) and isinstance(self.built[self.current],
                                                               tables.Table):
            return self.built[self.current]
        return None

    def _editable(self) -> bool:
        host = self.host()
        return host is not None and host._editable(quiet=True)

    def _modified(self):
        host = self.host()
        if host is not None:
            host.set_dirty()
            host.fill_properties()             # listes de fonctions de l'export PLECS
            # table([...]) des calculs entre signaux : fonctions relues
            if host.signals is not None and host.signals.view.isVisible():
                host.signals.reload()

    def reload(self, *_):
        """Relit le composant, reconstruit toutes les fonctions et redessine."""
        self.built = [self._build(d) for d in self.defs]
        if not self.defs:
            self.current = -1
        elif not 0 <= self.current < len(self.defs):
            self.current = 0
        editable = self._editable()
        self.view.actionAdd.setEnabled(editable)
        self.view.actionRemove.setEnabled(editable and bool(self.defs))
        self.view.tree.setEnabled(editable)
        self._fill_list()
        self._build_tree()
        self.refresh()

    def _build(self, definition: TableDef):
        try:
            return definition.build(self.component)
        except TableError as error:
            return error

    def _fill_list(self):
        widget = self.view.functions
        self._loading = True
        widget.clear()
        for definition, built in zip(self.defs, self.built):
            ok = isinstance(built, tables.Table)
            item = QtWidgets.QListWidgetItem(
                (built.title() if ok else "erreur") + f"  —  {definition.name}")
            item.setToolTip(built.summary() if ok else str(built))
            if not ok:
                item.setForeground(pg.mkColor("#d62728"))
            widget.addItem(item)
        widget.setCurrentRow(self.current)
        self._loading = False

    def _function_chosen(self, row: int):
        if self._loading:
            return
        self.current = row
        self.slice = {}
        self._build_tree()
        self.refresh()

    # ============================================================ ajout, suppression
    def add_function(self, *_, graphs=None):
        """
        Nouvelle fonction : graphiques donnés (noms), sinon le graphique choisi dans la
        fenêtre principale et ceux de mêmes grandeurs (réseaux à d'autres températures...).
        """
        component = self.component
        if component is None or not self._editable():
            return None
        if graphs is None:
            host = self.host()
            graph = getattr(host, "graph", None)
            if graph is None or graph.calibration is None:
                graph = next((g for g in component.graphs if g.calibration is not None), None)
            if graph is None:
                self.view.statusBar().showMessage("Il faut un graphique calibré", 6000)
                return None
            graphs = [g.name for g in tables.compatible_graphs(component, graph)]
        names = {d.name for d in component.tables}
        number = 1
        while f"F{number}" in names:
            number += 1
        definition = TableDef(name=f"F{number}", graphs=list(graphs))
        component.tables.append(definition)
        self.current = len(component.tables) - 1
        self.slice = {}
        self._modified()
        self.reload()
        return definition

    def remove_function(self, *_):
        component = self.component
        if component is None or not self._editable() or not 0 <= self.current < len(self.defs):
            return
        del component.tables[self.current]
        self.current = min(self.current, len(component.tables) - 1)
        self.slice = {}
        self._modified()
        self.reload()

    # ============================================================ définition
    def _build_tree(self):
        self._loading = True
        self.root.clearChildren()
        if not 0 <= self.current < len(self.defs):
            self.root.setName(GROUP)
            self._loading = False
            return
        definition = self.defs[self.current]
        component = self.component
        # graphiques proposés : ceux qui vont avec les graphiques choisis (même type, mêmes
        # grandeurs), sinon tous les graphiques calibrés
        chosen = [g for g in component.graphs if g.name in definition.graphs]
        offered = {g.name for c in chosen for g in tables.compatible_graphs(component, c)}
        offered |= set(definition.graphs)
        calibrated = [g for g in component.graphs if g.calibration is not None
                      and (not offered or g.name in offered)]
        built = self.built[self.current]
        x_axis = built.axes[0] if isinstance(built, tables.Table) else None
        unit = f" ({x_axis.unit})" if x_axis is not None and x_axis.unit else ""
        self.root.addChildren([
            {"name": "Nom", "type": "str", "value": definition.name},
            {"name": GRAPHS, "type": "group", "children": [
                {"name": g.name, "type": "bool", "value": g.name in definition.graphs,
                 "tip": f"{g.y_axis.quantity}({g.x_axis.quantity}) · {len(g.datasets)} courbe(s)"}
                for g in calibrated]},
            {"name": "Axes échangés", "type": "bool", "value": definition.swap,
             "tip": "x(y) depuis des courbes y(x) : VDS(ID) depuis ID(VDS)"},
            {"name": "Prolongement", "type": "list",
             "limits": {text: key for key, text in tables.EXTENDS.items()},
             "value": definition.extend,
             "tip": "Valeurs au-delà des points relevés d'une courbe"},
            {"name": "Points en x", "type": "int", "value": definition.count,
             "limits": (2, 2000)},
            {"name": AUTO_RANGE, "type": "bool",
             "value": definition.x_min is None and definition.x_max is None,
             "tip": "Grille de la plus petite à la plus grande abscisse relevée"},
            {"name": "x min" + unit, "type": "float", "decimals": 6,
             "value": definition.x_min if definition.x_min is not None
             else (float(x_axis.values[0]) if x_axis is not None else 0.0)},
            {"name": "x max" + unit, "type": "float", "decimals": 6,
             "value": definition.x_max if definition.x_max is not None
             else (float(x_axis.values[-1]) if x_axis is not None else 1.0)},
        ])
        auto = definition.x_min is None and definition.x_max is None
        for child in self.root.children()[-2:]:
            child.setOpts(enabled=not auto, readonly=auto)
        self._loading = False

    def _tree_changed(self, _param, changes):
        if self._loading or not 0 <= self.current < len(self.defs) or not self._editable():
            return
        definition = self.defs[self.current]
        changed = False
        for param, change, data in changes:
            if change != "value":
                continue
            name = param.name()
            parent = param.parent()
            if parent is not None and parent.name() == GRAPHS:
                graphs = [g.name() for g in parent.children() if g.value()]
                definition.graphs = graphs
            elif name == "Nom":
                definition.name = str(data).strip() or definition.name
            elif name == "Axes échangés":
                definition.swap = bool(data)
                definition.x_min = definition.x_max = None      # autre grandeur en x
            elif name == "Prolongement":
                definition.extend = data
            elif name == "Points en x":
                definition.count = int(data)
            elif name == AUTO_RANGE:
                if data:
                    definition.x_min = definition.x_max = None
                else:
                    definition.x_min = float(self.root.children()[-2].value())
                    definition.x_max = float(self.root.children()[-1].value())
            elif name.startswith("x min"):
                definition.x_min = float(data)
                if definition.x_max is None:
                    definition.x_max = float(self.root.children()[-1].value())
            elif name.startswith("x max"):
                definition.x_max = float(data)
                if definition.x_min is None:
                    definition.x_min = float(self.root.children()[-2].value())
            changed = True
        if not changed:
            return
        self._modified()
        self.built[self.current] = self._build(definition)
        rebuild_tree = any(p.name() in ("Axes échangés", AUTO_RANGE) or
                           (p.parent() is not None and p.parent().name() == GRAPHS)
                           for p, c, _ in changes if c == "value")
        if rebuild_tree:
            QtCore.QTimer.singleShot(0, self._build_tree)      # pas pendant le signal
        self._fill_list()
        self.slice = {k: v for k, v in self.slice.items() if self.table is not None
                      and k < len(self.table.axes) and v < len(self.table.axes[k].values)}
        self.refresh()

    def set_value(self, name: str, value, graph: str | None = None):
        """Change un réglage de la fonction choisie (tests, scripts)."""
        if graph is not None:
            self.root.child(GRAPHS).child(graph).setValue(value)
            return
        for child in self.root.children():
            if child.name() == name or child.name().startswith(name + " ("):
                child.setValue(value)
                return
        raise KeyError(name)

    # ============================================================ coupe
    def set_slice(self, axis: int, index: int):
        """Valeur choisie d'un paramètre au-delà du premier (axe >= 2)."""
        self.slice[axis] = index
        self.refresh(bar=False)          # listes gardées (appel depuis l'une d'elles)
        combo = self._combos.get(axis)
        if combo is not None and combo.currentIndex() != index:
            combo.blockSignals(True)
            combo.setCurrentIndex(index)
            combo.blockSignals(False)

    def _slice_index(self) -> tuple:
        """Indices des axes >= 2 de la coupe affichée."""
        table = self.table
        return tuple(min(self.slice.get(k, 0), len(table.axes[k].values) - 1)
                     for k in range(2, len(table.axes)))

    def _fill_slice_bar(self):
        bar = self.view.slice_bar
        while bar.count():
            item = bar.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._combos = {}
        table = self.table
        if table is None or len(table.axes) < 3:
            return
        for k in range(2, len(table.axes)):
            axis = table.axes[k]
            bar.addWidget(QtWidgets.QLabel(f"{axis.symbol} :"))
            combo = QtWidgets.QComboBox()
            for value in axis.values:
                combo.addItem(f"{value:g} {axis.unit}".strip())
            combo.setCurrentIndex(self._slice_index()[k - 2])
            combo.currentIndexChanged.connect(lambda i, k=k: self.set_slice(k, i))
            self._combos[k] = combo
            bar.addWidget(combo)
        bar.addStretch(1)

    def section(self) -> tuple:
        """
        Coupe affichée : (x, [(texte, y, origine)]) ; une ligne par valeur du premier
        paramètre (une seule sans paramètre).
        """
        table = self.table
        x = table.axes[0].values
        rest = self._slice_index()
        if len(table.axes) == 1:
            return x, [(table.output.symbol, table.values, table.origin)]
        axis = table.axes[1]
        rows = []
        for j, value in enumerate(axis.values):
            index = (slice(None), j) + rest
            rows.append((f"{axis.symbol} = {value:g} {axis.unit}".strip(),
                         table.values[index], table.origin[index]))
        return x, rows

    # ============================================================ affichage
    def refresh(self, bar: bool = True):
        if bar:
            self._fill_slice_bar()
        self._fill_summary()
        self._draw()
        self._fill_values()

    def _fill_summary(self):
        label = self.view.summary
        if not 0 <= self.current < len(self.built):
            label.setText("Aucune fonction : « Nouvelle fonction » part du graphique choisi "
                          "dans la fenêtre principale et des graphiques de mêmes grandeurs.")
            return
        built = self.built[self.current]
        if not isinstance(built, tables.Table):
            label.setText(f'<span style="color:#d62728">{built}</span>')
            return
        counts = ", ".join(f"{n} {name}" for name, n in built.counts().items() if n)
        lines = [f"<b>{built.summary()}</b>", f"{built.values.size} cases : {counts}",
                 f"{len(built.sources)} courbe(s) source(s)",
                 f"Dans les formules (calculs entre signaux) : <code>{built.usage()}</code>"]
        lines += [f"⚠ {w}" for w in built.warnings]
        label.setText("<br>".join(lines))

    def _draw(self):
        plot = self.view.plot.getPlotItem()
        plot.clear()
        self.view.legend.clear()
        table = self.table
        if table is None:
            plot.setLogMode(False, False)
            plot.setLabel("bottom", "")
            plot.setLabel("left", "")
            zoom.limit_empty(plot)
            return
        log_x, log_y = table.axes[0].log, table.output.log
        plot.setLogMode(log_x, log_y)
        plot.setLabel("bottom", table.axes[0].label())
        plot.setLabel("left", table.output.label())
        x, rows = self.section()
        xs, ys = [], []
        for j, (text, y, origin) in enumerate(rows):
            color = COLORS[j % len(COLORS)]
            dashed = pg.mkPen(color, width=1.5, style=QtCore.Qt.PenStyle.DashLine)
            if np.any(origin == EXTENDED):
                plot.addItem(pg.PlotDataItem(x, y, pen=dashed, connect="finite"))
            solid = np.where(origin != EXTENDED, y, np.nan)
            style = QtCore.Qt.PenStyle.DotLine if np.all(origin[origin != EMPTY] == BLENDED) \
                else QtCore.Qt.PenStyle.SolidLine
            item = pg.PlotDataItem(x, solid, pen=pg.mkPen(color, width=2, style=style),
                                   connect="finite", name=text)
            plot.addItem(item)
            xs.append(x)
            ys.append(y)
        # points relevés des courbes de la coupe
        rest = self._slice_index()
        for curve in self._source_curves():
            index = table.locate(curve)
            if index is None or tuple(index[1:]) != rest:
                continue
            px, py = table.points(curve)
            color = COLORS[(index[0] if index else 0) % len(COLORS)]
            plot.addItem(pg.ScatterPlotItem(px, py, size=5, pen=None,
                                            brush=pg.mkBrush(color)))
            xs.append(px)
            ys.append(py)
        zoom.limit_plot(plot, xs, ys, log_x, log_y)
        plot.enableAutoRange()

    def _source_curves(self) -> list:
        if not 0 <= self.current < len(self.defs) or self.component is None:
            return []
        return tables.component_curves(self.component, self.defs[self.current].graphs)

    def _fill_values(self):
        widget = self.view.values
        widget.clear()
        table = self.table
        if table is None:
            widget.setRowCount(0)
            widget.setColumnCount(0)
            return
        x, rows = self.section()
        unit = table.axes[0].unit
        widget.setColumnCount(len(x))
        widget.setRowCount(len(rows))
        widget.setHorizontalHeaderLabels([f"{v:.4g} {unit}".strip() for v in x])
        widget.setVerticalHeaderLabels([text for text, _, _ in rows])
        for r, (_, y, origin) in enumerate(rows):
            for c in range(len(x)):
                item = QtWidgets.QTableWidgetItem(_number(y[c]))
                item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight
                                      | QtCore.Qt.AlignmentFlag.AlignVCenter)
                color = CELL_COLORS.get(int(origin[c]))
                if color:
                    item.setBackground(QtGui.QColor(color))
                    item.setForeground(QtGui.QColor("#000000"))
                item.setToolTip(ORIGINS[int(origin[c])])
                widget.setItem(r, c, item)
        widget.resizeColumnsToContents()

    def table_text(self) -> str:
        """Coupe affichée en texte tabulé (en-têtes compris, virgule décimale)."""
        table = self.table
        if table is None:
            return ""
        x, rows = self.section()
        head = f"{table.output.symbol} \\ {table.axes[0].label()}"
        lines = ["\t".join([head] + [f"{v:.6g}" for v in x])]
        for text, y, _ in rows:
            lines.append("\t".join([text] + [f"{v:.6g}" if np.isfinite(v) else ""
                                             for v in y]))
        return "\n".join(lines).replace(".", ",")

    def copy_table(self, *_):
        text = self.table_text()
        if text:
            QtWidgets.QApplication.clipboard().setText(text)
            self.view.statusBar().showMessage("Table copiée", 4000)
