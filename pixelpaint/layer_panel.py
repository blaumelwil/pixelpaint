"""Layer panel: five numbered layers with thumbnails and per-layer buttons."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pixelpaint.layers import LAYER_COUNT, LayerStack

#: Edge length of one layer thumbnail (in screen pixels).
THUMBNAIL_SIZE = 40

#: Backdrop color behind transparent areas of a thumbnail.
THUMB_BACKDROP = QColor(128, 128, 128)

#: Highlight color marking the active layer row.
ACTIVE_HIGHLIGHT = QColor(255, 150, 0)


def _trash_icon_gray(style: QStyle) -> int:
    """Average gray level of the standard trash icon.

    Used to draw the custom eye icons in about the same brightness as the
    trash button next to them, whatever icon theme is active.
    """
    pixmap = style.standardIcon(QStyle.StandardPixmap.SP_TrashIcon).pixmap(16, 16)
    if pixmap.isNull():
        return 128
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    bits = image.constBits()
    stride = image.bytesPerLine()
    total = count = 0
    for row in range(image.height()):
        base = row * stride
        for col in range(image.width()):
            if bits[base + 4 * col + 3] > 128:
                blue, green, red = (bits[base + 4 * col + k] for k in range(3))
                total += (red + green + blue) // 3
                count += 1
    return total // count if count else 128


def _make_eye_icon(open: bool, gray: int) -> QIcon:
    """Draw an eye icon; a hidden eye carries a diagonal slash.

    Both variants use the same ``gray`` tone so showing and hiding a layer
    keeps a consistent icon brightness.
    """
    color = QColor(gray, gray, gray)
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color)
    pen.setWidthF(1.4)
    painter.setPen(pen)
    painter.drawEllipse(QRectF(1.5, 4.0, 13.0, 8.0))
    painter.setBrush(color)
    painter.drawEllipse(QPointF(8.0, 8.0), 2.2, 2.2)
    if not open:
        painter.drawLine(QPointF(2.0, 2.0), QPointF(14.0, 14.0))
    painter.end()
    return QIcon(pixmap)


def _make_merge_down_icon(gray: int) -> QIcon:
    """Draw a down arrow pointing onto a base line (merge into layer below).

    Uses the same ``gray`` tone as the trash and eye icons in the row.
    """
    color = QColor(gray, gray, gray)
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color)
    pen.setWidthF(1.4)
    painter.setPen(pen)
    painter.drawLine(QPointF(8.0, 1.5), QPointF(8.0, 9.0))
    painter.setBrush(color)
    painter.drawPolygon(
        QPolygonF([QPointF(4.5, 6.0), QPointF(11.5, 6.0), QPointF(8.0, 11.0)])
    )
    painter.drawLine(QPointF(2.5, 14.0), QPointF(13.5, 14.0))
    painter.end()
    return QIcon(pixmap)


class LayerThumbnailWidget(QWidget):
    """Shows a scaled preview of one layer; left-click activates it."""

    activated = Signal(int)

    def __init__(self, stack: LayerStack, index: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stack = stack
        self._index = index
        self.setFixedSize(QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self.rect()
        painter.fillRect(rect, THUMB_BACKDROP)

        if self._stack.is_ready:
            layer = self._stack.layer(self._index)
            scaled = layer.image.scaled(
                rect.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
            x = rect.x() + (rect.width() - scaled.width()) // 2
            y = rect.y() + (rect.height() - scaled.height()) // 2
            painter.drawImage(x, y, scaled)
            if not layer.visible:
                painter.fillRect(rect, QColor(255, 255, 255, 140))

        painter.setPen(QPen(QColor(60, 60, 60)))
        painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self._index)


class LayerRowWidget(QWidget):
    """One layer row: number, thumbnail and the hide/clear/merge buttons.

    A left-click anywhere on the row (outside the buttons) activates the
    layer; the active row is highlighted with a colored border and tint.
    """

    activated = Signal(int)

    def __init__(self, stack: LayerStack, index: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stack = stack
        self._index = index
        #: Eye icon tone matched to the trash button's gray level.
        self._icon_gray = _trash_icon_gray(self.style())

        number = QLabel(str(index + 1), self)
        number.setFixedWidth(14)
        font = number.font()
        font.setBold(True)
        number.setFont(font)
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.thumbnail = LayerThumbnailWidget(stack, index, self)

        self.hide_button = QToolButton(self)
        self.hide_button.setCheckable(True)
        self.hide_button.setChecked(True)
        self.hide_button.setIcon(_make_eye_icon(True, self._icon_gray))
        self.hide_button.setToolTip("Show or hide this layer")

        self.clear_button = QToolButton(self)
        self.clear_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon)
        )
        self.clear_button.setToolTip("Clear this layer")

        self.merge_button = QToolButton(self)
        self.merge_button.setIcon(_make_merge_down_icon(self._icon_gray))
        self.merge_button.setToolTip("Move content to the layer below")
        self.merge_button.setEnabled(index > 0)

        for button in (self.hide_button, self.clear_button, self.merge_button):
            button.setAutoRaise(True)

        layout = QHBoxLayout(self)
        layout.addWidget(number)
        layout.addWidget(self.thumbnail)
        layout.addWidget(self.hide_button)
        layout.addWidget(self.clear_button)
        layout.addWidget(self.merge_button)
        layout.addStretch(1)
        layout.setContentsMargins(4, 3, 4, 3)

        self.hide_button.toggled.connect(self._on_hide_toggled)
        self.clear_button.clicked.connect(self._on_clear_clicked)
        self.merge_button.clicked.connect(self._on_merge_clicked)
        self.thumbnail.activated.connect(self.activated)

    @property
    def index(self) -> int:
        return self._index

    # --- slots ---------------------------------------------------------------

    def _on_hide_toggled(self, visible: bool) -> None:
        self.hide_button.setIcon(_make_eye_icon(visible, self._icon_gray))
        self._stack.set_visible(self._index, visible)

    def sync_visibility(self, visible: bool) -> None:
        """Set the eye button to ``visible`` without re-triggering the stack."""
        self.hide_button.blockSignals(True)
        self.hide_button.setChecked(visible)
        self.hide_button.setIcon(_make_eye_icon(visible, self._icon_gray))
        self.hide_button.blockSignals(False)
        self.thumbnail.update()

    def _on_clear_clicked(self) -> None:
        self._stack.clear(self._index)

    def _on_merge_clicked(self) -> None:
        self._stack.merge_down(self._index)

    # --- events ----------------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self._index)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._stack.is_ready and self._stack.active_index == self._index:
            painter = QPainter(self)
            rect = self.rect()
            tint = QColor(ACTIVE_HIGHLIGHT)
            tint.setAlpha(45)
            painter.fillRect(rect, tint)
            pen = QPen(ACTIVE_HIGHLIGHT)
            pen.setWidth(2)
            painter.setPen(pen)
            painter.drawRect(rect.adjusted(1, 1, -2, -2))


class LayerPanelWidget(QWidget):
    """The layer panel shown below the color palette.

    Lists all layers from top (layer 5) to bottom (layer 1), mirroring
    their stacking order on the canvas. Clicking a row activates the
    layer; the active row is highlighted.
    """

    def __init__(self, stack: LayerStack, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stack = stack

        title = QLabel("Layers", self)
        title_font = title.font()
        title_font.setBold(True)
        title.setFont(title_font)

        layout = QVBoxLayout(self)
        layout.addWidget(title)

        #: Row widgets in visual order (top row = topmost layer first).
        self._rows: list[LayerRowWidget] = []
        #: The same rows indexed by layer index (0 = bottommost).
        self._rows_by_index: list[LayerRowWidget] = [None] * LAYER_COUNT
        for index in reversed(range(LAYER_COUNT)):
            row = LayerRowWidget(stack, index, self)
            row.activated.connect(self._on_row_activated)
            self._rows.append(row)
            self._rows_by_index[index] = row
            layout.addWidget(row)
        layout.addStretch(1)
        layout.setContentsMargins(8, 0, 8, 8)

        stack.active_changed.connect(self._on_active_changed)
        stack.content_changed.connect(self._on_content_changed)
        stack.visibility_changed.connect(self._on_visibility_changed)
        stack.reset.connect(self._on_stack_reset)

    # --- slots ---------------------------------------------------------------

    def _on_row_activated(self, index: int) -> None:
        self._stack.select(index)

    def _on_active_changed(self, index: int) -> None:
        for row in self._rows:
            row.update()

    def _on_content_changed(self, index: int) -> None:
        self._rows_by_index[index].thumbnail.update()

    def _on_visibility_changed(self, index: int) -> None:
        self._rows_by_index[index].sync_visibility(self._stack.layer(index).visible)

    def _on_stack_reset(self) -> None:
        for row in self._rows:
            self._on_visibility_changed(row.index)
            row.update()
