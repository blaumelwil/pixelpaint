"""Color palette panel: foreground/background colors and a fixed swatch grid."""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, QRect, QSize, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pixelpaint.colors import HUE_COLUMNS, PALETTE_COLORS

#: Edge length of one palette swatch (in screen pixels).
SWATCH_SIZE = 20

#: Edge length of the foreground/background squares (in screen pixels).
COLOR_FIELD_SIZE = 48

#: Offset between the overlapping foreground and background squares.
FIELD_OFFSET = 16


class ColorFieldWidget(QWidget):
    """Shows the current colors as two overlapping squares.

    The foreground square sits in front at the lower left, the background
    square behind it at the upper right (MS Paint style).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fg = QColor(Qt.GlobalColor.black)
        self._bg = QColor(Qt.GlobalColor.white)
        self.setFixedSize(
            QSize(COLOR_FIELD_SIZE + FIELD_OFFSET, COLOR_FIELD_SIZE + FIELD_OFFSET)
        )

    def set_colors(self, foreground: QColor, background: QColor) -> None:
        self._fg = QColor(foreground)
        self._bg = QColor(background)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        pen = QPen(QColor(60, 60, 60))
        painter.setPen(pen)
        s = COLOR_FIELD_SIZE

        bg_rect = QRect(FIELD_OFFSET, 0, s, s)
        fg_rect = QRect(0, FIELD_OFFSET, s, s)

        painter.fillRect(bg_rect, self._bg)
        painter.drawRect(bg_rect.adjusted(0, 0, -1, -1))
        # Foreground in front: fill over the overlap, then outline.
        painter.fillRect(fg_rect, self._fg)
        painter.drawRect(fg_rect.adjusted(0, 0, -1, -1))


class SwatchGridWidget(QWidget):
    """A fixed grid of color swatches.

    Left-click picks a foreground color, right-click a background color.
    The cells holding the current foreground/background colors are marked
    with a black/white outline.
    """

    foregroundPicked = Signal(QColor)
    backgroundPicked = Signal(QColor)

    def __init__(
        self,
        colors: list[QColor] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._colors = list(colors if colors is not None else PALETTE_COLORS)
        self._columns = HUE_COLUMNS
        self._rows = math.ceil(len(self._colors) / self._columns)
        self._fg = QColor(Qt.GlobalColor.black)
        self._bg = QColor(Qt.GlobalColor.white)

    def set_current_colors(self, foreground: QColor, background: QColor) -> None:
        self._fg = QColor(foreground)
        self._bg = QColor(background)
        self.update()

    def rect_for_index(self, index: int) -> QRect:
        """Screen rectangle of swatch ``index`` (for tests and tooltips)."""
        row, col = divmod(index, self._columns)
        return QRect(col * SWATCH_SIZE, row * SWATCH_SIZE, SWATCH_SIZE, SWATCH_SIZE)

    def index_at(self, pos) -> int | None:
        """The swatch index under widget position ``pos``, or ``None``."""
        col = pos.x() // SWATCH_SIZE
        row = pos.y() // SWATCH_SIZE
        if 0 <= col < self._columns and 0 <= row < self._rows:
            index = row * self._columns + col
            if index < len(self._colors):
                return index
        return None

    def sizeHint(self) -> QSize:
        return QSize(self._columns * SWATCH_SIZE, self._rows * SWATCH_SIZE)

    # --- events -------------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        if index is None:
            return
        color = self._colors[index]
        if event.button() == Qt.MouseButton.LeftButton:
            self.foregroundPicked.emit(color)
        elif event.button() == Qt.MouseButton.RightButton:
            self.backgroundPicked.emit(color)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        border = QPen(QColor(60, 60, 60))
        for index, color in enumerate(self._colors):
            rect = self.rect_for_index(index)
            painter.fillRect(rect, color)
            painter.setPen(border)
            painter.drawRect(rect.adjusted(0, 0, -1, -1))

        # Marker rings for the current colors (drawn last).
        for index, color in enumerate(self._colors):
            rect = self.rect_for_index(index)
            if color == self._fg:
                painter.setPen(QPen(QColor(0, 0, 0)))
                painter.drawRect(rect.adjusted(1, 1, -2, -2))
            if color == self._bg:
                painter.setPen(QPen(QColor(255, 255, 255)))
                painter.drawRect(rect.adjusted(3, 3, -4, -4))


class ColorPaletteWidget(QWidget):
    """The palette panel shown on the right side of the window.

    Contains the foreground/background color field, a swap button
    (shortcut ``x``) and the fixed swatch grid.
    """

    foreground_changed = Signal(QColor)
    background_changed = Signal(QColor)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._fg = QColor(Qt.GlobalColor.black)
        self._bg = QColor(Qt.GlobalColor.white)

        self.color_field = ColorFieldWidget(self)
        self.grid = SwatchGridWidget(parent=self)

        self.swap_action = QAction("Swap", self)
        self.swap_action.setShortcut(QKeySequence(Qt.Key.Key_X))
        self.swap_action.setStatusTip("Swap foreground and background color")
        self.swap_action.triggered.connect(self.swap_colors)

        swap_button = QToolButton(self)
        swap_button.setDefaultAction(self.swap_action)
        swap_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)

        # Read-only hex readouts for the current colors (selectable/copyable).
        self.fg_hex_edit = QLineEdit(self)
        self.fg_hex_edit.setReadOnly(True)
        self.fg_hex_edit.setMaxLength(7)
        self.fg_hex_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fg_hex_edit.setToolTip("Foreground color (RGB hex)")

        self.bg_hex_edit = QLineEdit(self)
        self.bg_hex_edit.setReadOnly(True)
        self.bg_hex_edit.setMaxLength(7)
        self.bg_hex_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bg_hex_edit.setToolTip("Background color (RGB hex)")

        top_row = QHBoxLayout()
        top_row.addWidget(self.color_field)
        top_row.addWidget(swap_button, alignment=Qt.AlignmentFlag.AlignTop)
        top_row.addStretch(1)

        hex_row = QHBoxLayout()
        hex_row.addWidget(self.fg_hex_edit)
        hex_row.addWidget(self.bg_hex_edit)

        layout = QVBoxLayout(self)
        layout.addLayout(top_row)
        layout.addLayout(hex_row)
        layout.addWidget(self.grid)
        layout.addStretch(1)
        layout.setContentsMargins(8, 8, 8, 8)

        self.grid.foregroundPicked.connect(self.set_foreground_color)
        self.grid.backgroundPicked.connect(self.set_background_color)

    # --- public interface ----------------------------------------------------

    @property
    def foreground_color(self) -> QColor:
        return QColor(self._fg)

    @property
    def background_color(self) -> QColor:
        return QColor(self._bg)

    def set_foreground_color(self, color: QColor) -> None:
        self._fg = QColor(color)
        self._refresh()
        self.foreground_changed.emit(QColor(self._fg))

    def set_background_color(self, color: QColor) -> None:
        self._bg = QColor(color)
        self._refresh()
        self.background_changed.emit(QColor(self._bg))

    def swap_colors(self) -> None:
        """Exchange foreground and background colors."""
        self._fg, self._bg = self._bg, self._fg
        self._refresh()
        self.foreground_changed.emit(QColor(self._fg))
        self.background_changed.emit(QColor(self._bg))

    # --- internals -------------------------------------------------------------

    def _refresh(self) -> None:
        self.color_field.set_colors(self._fg, self._bg)
        self.grid.set_current_colors(self._fg, self._bg)
        self.fg_hex_edit.setText(self._fg.name(QColor.NameFormat.HexRgb).upper())
        self.bg_hex_edit.setText(self._bg.name(QColor.NameFormat.HexRgb).upper())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Ensure the readouts are correct before any color has changed.
        self._refresh()
