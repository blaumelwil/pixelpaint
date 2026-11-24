"""Dialog for creating a new image."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QSpinBox,
)

#: Square preset resolutions offered in the dropdown (in pixels).
PRESET_SIZES: tuple[int, ...] = (16, 32, 64, 128, 256)

#: Maximum allowed width and height (in pixels).
MAX_SIZE = 1024

#: Default resolution preselected when the dialog opens.
DEFAULT_SIZE = 64

_CUSTOM_TEXT = "Custom..."


class NewImageDialog(QDialog):
    """Ask the user for a new image resolution.

    Offers square presets from :data:`PRESET_SIZES` and free width/height
    entry up to :data:`MAX_SIZE`. Editing the spin boxes switches the
    dropdown to ``Custom...``; selecting a preset updates the spin boxes.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("New Image")
        self.setModal(True)

        self._updating = False  # guards against signal recursion

        self._combo = QComboBox()
        for size in PRESET_SIZES:
            self._combo.addItem(f"{size} × {size}")
        self._combo.addItem(_CUSTOM_TEXT)

        self._width = self._make_spin(DEFAULT_SIZE)
        self._height = self._make_spin(DEFAULT_SIZE)

        form = QFormLayout(self)
        form.addRow("Resolution:", self._combo)
        form.addRow("Width:", self._width)
        form.addRow("Height:", self._height)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        default_index = self._combo.findText(f"{DEFAULT_SIZE} × {DEFAULT_SIZE}")
        self._combo.setCurrentIndex(default_index)

        self._combo.currentIndexChanged.connect(self._on_preset_selected)
        self._width.valueChanged.connect(self._on_custom_edited)
        self._height.valueChanged.connect(self._on_custom_edited)

    def _make_spin(self, value: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(1, MAX_SIZE)
        spin.setValue(value)
        spin.setSuffix(" px")
        return spin

    def _on_preset_selected(self, index: int) -> None:
        """Fill the spin boxes when a preset is chosen from the dropdown."""
        text = self._combo.itemText(index)
        if text == _CUSTOM_TEXT or self._updating:
            return
        size = int(text.split(" × ")[0])
        self._updating = True
        self._width.setValue(size)
        self._height.setValue(size)
        self._updating = False

    def _on_custom_edited(self, *_: object) -> None:
        """Switch to ``Custom...`` unless the values match the current preset."""
        if self._updating:
            return
        expected = f"{self._width.value()} × {self._height.value()}"
        index = self._combo.findText(expected)
        if index < 0:
            index = self._combo.findText(_CUSTOM_TEXT)
        self._updating = True
        self._combo.setCurrentIndex(index)
        self._updating = False

    def image_size(self) -> QSize:
        """The resolution chosen by the user."""
        return QSize(self._width.value(), self._height.value())
