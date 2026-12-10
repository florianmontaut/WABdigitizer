# view/group_tree.py
"""
Arborescence du composant : groupes (dossiers) > graphiques > courbes. Un graphique se
glisse sur un autre groupe (le dossier, ou un graphique ou une courbe de ce groupe) :
signal graph_dropped(indice du graphique, clé du groupe). Le modèle n'est pas modifié
par le glisser : le contrôleur change le groupe du graphique et reconstruit l'arbre.
"""
from PyQt6 import QtCore, QtWidgets

ROLE = QtCore.Qt.ItemDataRole.UserRole + 1          # (graphique, courbe ou None) ; None : groupe
GROUP_ROLE = QtCore.Qt.ItemDataRole.UserRole + 2    # clé du groupe (dossier et ses éléments)


class GroupTree(QtWidgets.QTreeView):
    graph_dropped = QtCore.pyqtSignal(int, str)
    tab_pressed = QtCore.pyqtSignal(int)        # Tab : +1, Maj+Tab : -1 (courbe à compléter)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.DragDrop)
        self._dragged = None                # indice du graphique glissé

    def event(self, event):
        # Tab passerait au widget suivant : courbe à compléter suivante / précédente
        if (event.type() == QtCore.QEvent.Type.KeyPress
                and event.key() in (QtCore.Qt.Key.Key_Tab, QtCore.Qt.Key.Key_Backtab)):
            back = (event.key() == QtCore.Qt.Key.Key_Backtab
                    or event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
            self.tab_pressed.emit(-1 if back else 1)
            event.accept()
            return True
        return super().event(event)

    @staticmethod
    def graph_of(index):
        """Indice du graphique d'un élément « graphique », sinon None."""
        data = index.data(ROLE) if index.isValid() else None
        return data[0] if data is not None and data[1] is None else None

    def startDrag(self, actions):
        self._dragged = self.graph_of(self.currentIndex())
        if self._dragged is None:              # seuls les graphiques se déplacent
            return
        super().startDrag(QtCore.Qt.DropAction.MoveAction)
        self._dragged = None

    def _target(self, event):
        index = self.indexAt(event.position().toPoint())
        return index.data(GROUP_ROLE) if index.isValid() else None

    def dragEnterEvent(self, event):
        if event.source() is self and self._dragged is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.source() is self and self._dragged is not None and self._target(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        group = self._target(event)
        dragged = self._dragged
        # aucun déplacement dans le modèle : le contrôleur reconstruit l'arbre
        event.setDropAction(QtCore.Qt.DropAction.IgnoreAction)
        event.accept()
        if group and dragged is not None:
            self.graph_dropped.emit(dragged, group)
