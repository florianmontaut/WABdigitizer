# view/tables_window.py
"""
Fenêtre « Fonctions tabulées » (non modale) :
    gauche   fonctions du composant (ajouter, supprimer), définition de la fonction
             choisie (nom, graphiques sources, axes échangés, prolongement, grille de x),
             résumé et avertissements
    droite   coupe : une courbe par valeur du premier paramètre, aux valeurs choisies des
             autres (listes au-dessus du graphique) ; points relevés en marqueurs, parties
             prolongées en pointillés ; table des valeurs de la coupe (cases colorées
             selon leur origine : relevée, interpolée, prolongée, vide)
Le contrôleur (controller/tables_controller.py) remplit et redessine.
"""
import pyqtgraph as pg
import pyqtgraph.parametertree as ptree
from PyQt6 import QtCore, QtGui, QtWidgets

from qtsocle import theme


class TablesWindow(QtWidgets.QMainWindow):
    closing = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent, QtCore.Qt.WindowType.Window)
        self.setWindowTitle("Fonctions tabulées")
        self.resize(1300, 820)
        bar = self.addToolBar("Fonctions")
        bar.setMovable(False)
        self.actionAdd = QtGui.QAction("Nouvelle fonction", self)
        self.actionAdd.setToolTip("Fonction tabulée depuis le graphique choisi et ceux de "
                                  "mêmes grandeurs (réseaux à d'autres températures...)")
        theme.set_action_icon(self.actionAdd, "curve_add")
        self.actionRemove = QtGui.QAction("Supprimer la fonction", self)
        theme.set_action_icon(self.actionRemove, "trash")
        self.actionRefresh = QtGui.QAction("Reconstruire", self)
        self.actionRefresh.setToolTip("Relire les courbes du composant et reconstruire")
        theme.set_action_icon(self.actionRefresh, "redo")
        self.actionCopy = QtGui.QAction("Copier la table", self)
        self.actionCopy.setToolTip("Valeurs de la coupe affichée (collage Excel)")
        theme.set_action_icon(self.actionCopy, "table")
        for act in (self.actionAdd, self.actionRemove, self.actionRefresh, self.actionCopy):
            bar.addAction(act)

        self.functions = QtWidgets.QListWidget()
        self.functions.setToolTip("Fonctions tabulées du composant (enregistrées dans le "
                                  "projet)")
        self.tree = ptree.ParameterTree(showHeader=False)
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.summary)
        left = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        left.addWidget(self.functions)
        left.addWidget(self.tree)
        left.addWidget(scroll)
        left.setSizes([140, 420, 200])

        self.slice_bar = QtWidgets.QHBoxLayout()       # un choix par paramètre fixé
        self.slice_bar.setContentsMargins(0, 0, 0, 0)
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.legend = self.plot.addLegend(offset=(10, 10))
        self.values = QtWidgets.QTableWidget()
        self.values.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.values.setToolTip("Valeurs de la coupe ; couleur = origine de la case")
        self.legend_label = QtWidgets.QLabel()
        top = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(top)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self.slice_bar)
        lay.addWidget(self.plot, 1)
        bottom = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(bottom)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.values, 1)
        lay.addWidget(self.legend_label)
        right = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        right.addWidget(top)
        right.addWidget(bottom)
        right.setSizes([520, 260])
        split = QtWidgets.QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 3)
        split.setSizes([360, 940])
        self.setCentralWidget(split)
        self.statusBar()
        self.refresh_theme()

    def refresh_theme(self):
        self.plot.setBackground(theme.colors()["graph_bg"])

    def closeEvent(self, event):
        self.closing.emit()
        super().closeEvent(event)
