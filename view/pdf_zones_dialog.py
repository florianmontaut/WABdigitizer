# view/pdf_zones_dialog.py
"""
Saisie manuelle des graphiques d'une datasheet PDF : pages affichées une à une (rendu
pypdfium2, déjà utilisé par l'import), cadre tracé à la souris comme avec l'outil
Capture de Windows. Zones déjà extraites automatiquement grisées, zones désignées à la
main teintées ; clic droit sur une zone manuelle : retirée. Le dialogue rend la liste
des zones manuelles (page, cadre en points du PDF, graphique déjà importé ou None).
"""
from PyQt6 import QtCore, QtGui, QtWidgets

from model import pdfimport
from .pdf_import_dialog import array_to_qimage

DISPLAY_DPI = 110          # rendu à l'écran (le graphique, lui, est découpé à 200 dpi)
MIN_SIZE = 12              # côté minimal d'un cadre tracé, pixels de l'écran
AUTO_COLOR = QtGui.QColor(110, 110, 110)
MANUAL_COLOR = QtGui.QColor(30, 110, 200)


class PageView(QtWidgets.QGraphicsView):
    """Page affichée ; cadre tracé au bouton gauche, zones grisées, clic droit : retirer."""
    zone_drawn = QtCore.pyqtSignal(QtCore.QRectF)        # coordonnées de la page affichée
    zone_removed = QtCore.pyqtSignal(int)                # indice de la zone manuelle

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QtWidgets.QGraphicsScene(self))
        self.setBackgroundBrush(QtGui.QColor(90, 90, 90))
        self.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
        self.page_item = self.scene().addPixmap(QtGui.QPixmap())
        self.rubber = None                 # cadre en cours de tracé
        self._start = None
        self.zone_items = []               # [(indice manuel ou None, item)]

    # ------------------------------------------------------------ page et zones
    def set_page(self, pixmap: QtGui.QPixmap):
        self.page_item.setPixmap(pixmap)
        self.scene().setSceneRect(QtCore.QRectF(pixmap.rect()))

    def set_zones(self, zones):
        """zones : [(QRectF, texte, indice manuel ou None)]."""
        for _, item in self.zone_items:
            self.scene().removeItem(item)
        self.zone_items = []
        for rect, text, index in zones:
            color = AUTO_COLOR if index is None else MANUAL_COLOR
            fill = QtGui.QColor(color)
            fill.setAlpha(80)
            pen = QtGui.QPen(color, 2)
            pen.setCosmetic(True)
            if index is None:
                pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            item = self.scene().addRect(rect, pen, QtGui.QBrush(fill))
            label = QtWidgets.QGraphicsSimpleTextItem(text, item)
            label.setBrush(QtGui.QBrush(color.darker(150)))
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            label.setPos(rect.left() + 4, rect.top() + 2)
            item.setToolTip(text + ("" if index is None else "\nclic droit : retirer"))
            self.zone_items.append((index, item))

    def fit_width(self):
        rect = self.scene().sceneRect()
        if rect.width() > 0:
            scale = (self.viewport().width() - 4) / rect.width()
            self.resetTransform()
            self.scale(scale, scale)

    # ------------------------------------------------------------ souris
    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._start = self.mapToScene(event.position().toPoint())
            pen = QtGui.QPen(MANUAL_COLOR, 2, QtCore.Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            self.rubber = self.scene().addRect(QtCore.QRectF(self._start, self._start), pen)
            return
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            index = self.zone_at(self.mapToScene(event.position().toPoint()))
            if index is not None:
                self.zone_removed.emit(index)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.rubber is not None and self._start is not None:
            end = self.mapToScene(event.position().toPoint())
            self.rubber.setRect(QtCore.QRectF(self._start, end).normalized())
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.rubber is not None:
            rect = self.rubber.rect().intersected(self.scene().sceneRect())
            self.scene().removeItem(self.rubber)
            self.rubber, self._start = None, None
            on_screen = self.mapFromScene(rect).boundingRect()
            if on_screen.width() >= MIN_SIZE and on_screen.height() >= MIN_SIZE:
                self.zone_drawn.emit(rect)
            return
        super().mouseReleaseEvent(event)

    def zone_at(self, point: QtCore.QPointF):
        """Zone manuelle sous le point (la plus petite), ou None."""
        hits = [(item.rect().width() * item.rect().height(), index)
                for index, item in self.zone_items
                if index is not None and item.rect().contains(point)]
        return min(hits)[1] if hits else None

    def wheelEvent(self, event):
        if event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:   # zoom
            factor = 1.25 if event.angleDelta().y() > 0 else 0.8
            self.scale(factor, factor)
            return
        super().wheelEvent(event)


class PdfZonesDialog(QtWidgets.QDialog):
    """Désigner les graphiques d'un PDF à la main (voir le module)."""

    def __init__(self, path, auto_zones, zones, parent=None, start_page=1):
        """
        auto_zones : [(page, cadre, titre)] extraites automatiquement (grisées) ;
        zones : [(page, cadre, objet)] manuelles déjà importées (objet rendu tel quel).
        Cadres en points du PDF (x0, y0, x1, y1), y vers le haut.
        """
        super().__init__(parent)
        self.setWindowTitle(f"Saisie manuelle des graphiques — {path.name}")
        self.resize(1000, 900)
        self.path = path
        self.auto_zones = list(auto_zones)
        self.zones = [list(z) for z in zones]
        self.pages = pdfimport.page_count(path)
        self.page = min(max(start_page, 1), self.pages)
        self._rendered = {}                 # page -> (QPixmap, (gauche, haut))

        help_text = QtWidgets.QLabel(
            "Tracer un cadre autour d'un graphique (graduations comprises) pour l'ajouter ; "
            "clic droit sur une zone bleue : la retirer. Gris : déjà extrait. "
            "Ctrl + molette : zoom.")
        help_text.setWordWrap(True)
        self.previous = QtWidgets.QPushButton("◀ Page précédente")
        self.next = QtWidgets.QPushButton("Page suivante ▶")
        self.number = QtWidgets.QSpinBox()
        self.number.setRange(1, self.pages)
        self.number.setSuffix(f" / {self.pages}")
        fit = QtWidgets.QPushButton("Pleine largeur")
        self.count = QtWidgets.QLabel()
        bar = QtWidgets.QHBoxLayout()
        for widget in (self.previous, self.number, self.next, fit):
            bar.addWidget(widget)
        bar.addStretch(1)
        bar.addWidget(self.count)
        self.view = PageView()
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok
                                             | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText(
            "Valider les zones")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(help_text)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)
        layout.addWidget(buttons)

        self.previous.clicked.connect(lambda: self.show_page(self.page - 1))
        self.next.clicked.connect(lambda: self.show_page(self.page + 1))
        self.number.valueChanged.connect(self.show_page)
        fit.clicked.connect(self.view.fit_width)
        self.view.zone_drawn.connect(self.add_rect)
        self.view.zone_removed.connect(self.remove_zone)
        for key, step in ((QtGui.QKeySequence.StandardKey.MoveToNextPage, 1),
                          (QtGui.QKeySequence.StandardKey.MoveToPreviousPage, -1)):
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            shortcut.activated.connect(lambda step=step: self.show_page(self.page + step))
        self.show_page(self.page)

    # ------------------------------------------------------------ pages
    def _render(self, page):
        if page not in self._rendered:
            image, origin = pdfimport.render_page(self.path, page, DISPLAY_DPI)
            self._rendered[page] = (QtGui.QPixmap.fromImage(array_to_qimage(image)), origin)
        return self._rendered[page]

    def show_page(self, page):
        page = min(max(int(page), 1), self.pages)
        first = self.view.page_item.pixmap().isNull()      # première page : pleine largeur
        self.page = page
        pixmap, _ = self._render(page)
        self.view.set_page(pixmap)
        self.number.blockSignals(True)
        self.number.setValue(page)
        self.number.blockSignals(False)
        self.previous.setEnabled(page > 1)
        self.next.setEnabled(page < self.pages)
        self._draw_zones()
        if first:
            QtCore.QTimer.singleShot(0, self.view.fit_width)
        self.view.verticalScrollBar().setValue(0)

    # ------------------------------------------------------------ coordonnées
    def to_rect(self, box) -> QtCore.QRectF:
        """Cadre du PDF -> rectangle de la page affichée."""
        _, (left, top) = self._render(self.page)
        k = DISPLAY_DPI / 72.0
        x0, y0, x1, y1 = box
        return QtCore.QRectF((x0 - left) * k, (top - y1) * k, (x1 - x0) * k, (y1 - y0) * k)

    def to_box(self, rect: QtCore.QRectF) -> tuple:
        """Rectangle de la page affichée -> cadre du PDF (x0, y0, x1, y1)."""
        _, (left, top) = self._render(self.page)
        k = DISPLAY_DPI / 72.0
        return (left + rect.left() / k, top - rect.bottom() / k,
                left + rect.right() / k, top - rect.top() / k)

    # ------------------------------------------------------------ zones
    def _draw_zones(self):
        items = [(self.to_rect(box), f"auto : {title}", None)
                 for page, box, title in self.auto_zones if page == self.page]
        manual = [(i, z) for i, z in enumerate(self.zones) if z[0] == self.page]
        items += [(self.to_rect(z[1]), f"manuel {n + 1}" + (" (importé)" if z[2] else ""), i)
                  for n, (i, z) in enumerate(manual)]
        page = self.view.scene().sceneRect()          # zones (marges comprises) dans la page
        self.view.set_zones([(rect.intersected(page), text, index)
                             for rect, text, index in items])
        total = len(self.zones)
        self.count.setText(f"{total} zone{'s' if total > 1 else ''} manuelle"
                           f"{'s' if total > 1 else ''}")

    def add_rect(self, rect: QtCore.QRectF):
        self.add_zone(self.page, self.to_box(rect))

    def add_zone(self, page, box):
        """Zone ajoutée (tests : sans souris)."""
        self.zones.append([page, tuple(float(v) for v in box), None])
        self._draw_zones()

    def remove_zone(self, index):
        if 0 <= index < len(self.zones):
            del self.zones[index]
            self._draw_zones()

    def result_zones(self) -> list:
        """[(page, cadre, objet ou None)] : zones manuelles gardées ou ajoutées."""
        return [tuple(z) for z in self.zones]
