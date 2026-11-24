"""Pattern selection panel shown below the color palette."""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, QRect, QSize, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QVBoxLayout, QWidget

from pixelpaint.patterns import PATTERNS, Pattern, TILE

#: Edge length of one pattern icon (in screen pixels).
ICON_SIZE = 20

#: Number of icons per row in the pattern grid.
PATTERN_COLUMNS = 10


class PatternGridWidget(QWidget):
    """Exclusive grid of pattern icons painted in the current colors.

    Each icon shows its tile at native size; clicking one selects it and
    emits :attr:`pattern_selected`. The icons preview the current
    foreground/background colors and repaint whenever they change.
    """

    #: Emitted with the newly selected :class:`Pattern`.
    pattern_selected = Signal(object)

    def __init__(
        self,
        patterns: tuple[Pattern, ...] = PATTERNS,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._patterns = tuple(patterns)
        self._columns = PATTERN_COLUMNS
        self._rows = math.ceil(len(self._patterns) / self._columns)
        self._current = self._patterns[0]  # SOLID: plain strokes
        self._fg = QColor(Qt.GlobalColor.black)
        self._bg = QColor(Qt.GlobalColor.white)

    def current_pattern(self) -> Pattern:
        """The selected pattern."""
        return self._current

    def set_foreground_color(self, color: QColor) -> None:
        self._fg = QColor(color)
        self.update()

    def set_background_color(self, color: QColor) -> None:
        self._bg = QColor(color)
        self.update()

    def rect_for_index(self, index: int) -> QRect:
        """Screen rectangle of icon ``index`` (for tests and tooltips)."""
        row, col = divmod(index, self._columns)
        return QRect(col * ICON_SIZE, row * ICON_SIZE, ICON_SIZE, ICON_SIZE)

    def index_at(self, pos) -> int | None:
        """The icon index under widget position ``pos``, or ``None``."""
        col = pos.x() // ICON_SIZE
        row = pos.y() // ICON_SIZE
        if 0 <= col < self._columns and 0 <= row < self._rows:
            index = row * self._columns + col
            if index < len(self._patterns):
                return index
        return None

    def sizeHint(self) -> QSize:
        return QSize(
            self._columns * ICON_SIZE, self._rows * ICON_SIZE
        )

    # --- events -------------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        index = self.index_at(event.position().toPoint())
        if index is None:
            return
        pattern = self._patterns[index]
        if pattern != self._current:
            self._current = pattern
            self.update()
        self.pattern_selected.emit(pattern)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        border = QPen(QColor(60, 60, 60))
        inset = (ICON_SIZE - TILE) // 2
        for index, pattern in enumerate(self._patterns):
            rect = self.rect_for_index(index)
            painter.fillRect(rect, self._bg)
            painter.setPen(border)
            painter.drawRect(rect.adjusted(0, 0, -1, -1))
            # Tile at native size: one pixel per cell, fg cells only.
            origin_x, origin_y = rect.x() + inset, rect.y() + inset
            for row in range(TILE):
                base = row * TILE
                for col in range(TILE):
                    if pattern.cells[base + col]:
                        painter.fillRect(
                            QRect(origin_x + col, origin_y + row, 1, 1), self._fg
                        )
            if pattern == self._current:  # selection marker (drawn last)
                painter.setPen(QPen(QColor(0, 0, 0)))
                painter.drawRect(rect.adjusted(1, 1, -2, -2))


class PatternPanelWidget(QWidget):
    """The pattern grid plus the "Keep background" checkbox."""

    #: Emitted with the newly selected :class:`Pattern`.
    pattern_changed = Signal(object)
    #: Emitted with the new state of the "Keep background" checkbox.
    keep_background_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self.grid = PatternGridWidget(parent=self)
        self.keep_background_box = QCheckBox("Keep background", self)
        self.keep_background_box.setToolTip(
            "Do not paint the pattern's background color —\n"
            "only its foreground pixels are drawn"
        )

        self.grid.pattern_selected.connect(self.pattern_changed)
        self.keep_background_box.toggled.connect(self.keep_background_changed)

        layout = QVBoxLayout(self)
        layout.addWidget(self.grid, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.keep_background_box)
        layout.setContentsMargins(8, 8, 8, 8)

    # --- pass-through interface ----------------------------------------------

    def current_pattern(self) -> Pattern:
        """The selected pattern."""
        return self.grid.current_pattern()

    def keep_background(self) -> bool:
        """Whether the "Keep background" checkbox is active."""
        return self.keep_background_box.isChecked()

    def set_foreground_color(self, color: QColor) -> None:
        self.grid.set_foreground_color(color)

    def set_background_color(self, color: QColor) -> None:
        self.grid.set_background_color(color)
