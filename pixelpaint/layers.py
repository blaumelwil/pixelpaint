"""The fixed stack of painting layers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter

#: Number of painting layers; index 0 is the bottommost layer (layer 1).
LAYER_COUNT = 5

#: Maximum number of undo steps kept in memory.
HISTORY_LIMIT = 32


@dataclass(frozen=True)
class _Snapshot:
    """The complete document state at one point in time."""

    width: int
    height: int
    active_index: int
    #: One ``(image, visible)`` pair per layer, bottommost first.
    layers: tuple[tuple[QImage, bool], ...]


class Layer:
    """One painting layer: a transparent image plus its visibility."""

    def __init__(self, width: int, height: int) -> None:
        self.image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        self.image.fill(Qt.GlobalColor.transparent)
        self.visible: bool = True


class LayerStack(QObject):
    """Five fixed painting layers with one active layer.

    Index 0 is the bottommost layer (shown as layer 1 in the panel); the
    layers are stacked bottom-up when displayed and drawing always targets
    the active layer.
    """

    #: Emitted with the new active index whenever the active layer changes.
    active_changed = Signal(int)
    #: Emitted with a layer index after its content was modified.
    content_changed = Signal(int)
    #: Emitted with a layer index after its visibility was toggled.
    visibility_changed = Signal(int)
    #: Emitted after all layers were recreated at a new image size.
    reset = Signal()
    #: Emitted whenever the selected cell set changed (for menu states).
    selection_changed = Signal()
    #: Emitted whenever the undo/redo stacks changed (for menu states).
    history_changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._layers: list[Layer] = []
        self._active = 0
        #: The selected cells, or ``None`` while nothing is selected. Not
        #: part of the undo snapshots: undoing an edit leaves the selection
        #: exactly where it was.
        self._selection: frozenset[tuple[int, int]] | None = None
        self._undo: list[_Snapshot] = []
        self._redo: list[_Snapshot] = []
        self._pending: _Snapshot | None = None
        self._in_edit = False
        self._dirty = False
        self._edit_depth = 0

    # --- public interface ---------------------------------------------------

    @property
    def is_ready(self) -> bool:
        """Whether the layers have been created with a concrete size."""
        return bool(self._layers)

    @property
    def width(self) -> int:
        """Image width of the layers, or 0 when not sized yet."""
        return self._layers[0].image.width() if self.is_ready else 0

    @property
    def height(self) -> int:
        """Image height of the layers, or 0 when not sized yet."""
        return self._layers[0].image.height() if self.is_ready else 0

    @property
    def active_index(self) -> int:
        """Index of the currently active layer (0 = bottommost)."""
        return self._active

    @property
    def has_painted_pixels(self) -> bool:
        """Whether any layer holds at least one non-transparent pixel.

        Computed on demand, so cleared layers stop counting; hidden layers
        still do as long as they hold content. In premultiplied ARGB32 a
        fully transparent pixel is all zero bytes, so it suffices to look
        for any non-zero byte in the raw image data.
        """
        for layer in self._layers:
            bits = layer.image.constBits()
            if any(bits[i] for i in range(layer.image.sizeInBytes())):
                return True
        return False

    def layer(self, index: int) -> Layer:
        """The layer at ``index`` (0 = bottommost)."""
        return self._layers[index]

    def flatten(self) -> QImage:
        """All visible layers composited bottom-up into one image.

        The result matches what the canvas shows: hidden layers are left
        out entirely, semi-transparent pixels are alpha-blended, and
        cells no visible layer paints stay fully transparent. Shared by
        the display (see ``CanvasWidget._composited``) and the PNG
        export (see :func:`pixelpaint.fileformat.export_png`), so both
        always show exactly the same image.
        """
        composite = QImage(
            self.width,
            self.height,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        composite.fill(Qt.GlobalColor.transparent)
        merge = QPainter(composite)
        for layer in self._layers:
            if layer.visible:
                merge.drawImage(0, 0, layer.image)
        merge.end()
        return composite

    def set_size(self, width: int, height: int) -> None:
        """Recreate all layers as new fully transparent images."""
        self._layers = [Layer(width, height) for _ in range(LAYER_COUNT)]
        self._active = 0
        self.set_selection(None)
        self.clear_history()
        self.reset.emit()

    def load(
        self,
        width: int,
        height: int,
        layers: list[tuple[QImage, bool]],
        active_index: int = 0,
    ) -> None:
        """Replace all layers with ``layers`` (bottommost first).

        Each entry is a ``(image, visible)`` pair as produced by
        :func:`pixelpaint.fileformat.load_image`; the images must all have
        the given size. Emits :attr:`reset` so canvas and panel refresh.
        """
        self._layers = []
        for image, visible in layers:
            layer = Layer(width, height)
            layer.image = image.convertToFormat(
                QImage.Format.Format_ARGB32_Premultiplied
            )
            layer.visible = visible
            self._layers.append(layer)
        self._active = max(0, min(len(layers) - 1, active_index))
        self.set_selection(None)
        self.clear_history()
        self.reset.emit()

    # --- selection ----------------------------------------------------------

    @property
    def selection(self) -> frozenset[tuple[int, int]] | None:
        """The selected ``(col, row)`` cells, or ``None`` when nothing is.

        An arbitrary cell set — not necessarily rectangular — so a rotated
        rectangle selection and its inverted complement are both expressible
        (see :func:`pixelpaint.canvas.CanvasWidget.invert_selection`).
        """
        return self._selection

    def set_selection(self, cells: frozenset[tuple[int, int]] | None) -> None:
        """Make ``cells`` the selected area; ``None`` (or an empty set)
        clears it. Emits :attr:`selection_changed` on any real change.

        While a selection is active, :meth:`paint_pixel` ignores every cell
        outside it, so all painting tools — and pasting — apply only inside
        the selected area. Layer panel operations (clear, merge) are not
        constrained by it.
        """
        if not cells:
            cells = None
        if cells != self._selection:
            self._selection = cells
            self.selection_changed.emit()

    # --- active layer ---------------------------------------------------------

    def select(self, index: int) -> None:
        """Make the layer at ``index`` the active one (if it exists)."""
        if not self.is_ready or index == self._active:
            return
        if 0 <= index < len(self._layers):
            self._active = index
            self.active_changed.emit(index)

    def raise_active(self) -> None:
        """Move the active layer one level up (no-op at the topmost)."""
        self.select(self._active + 1)

    def lower_active(self) -> None:
        """Move the active layer one level down (no-op at the bottommost)."""
        self.select(self._active - 1)

    def move_active(self, delta: int) -> bool:
        """Swap the active layer with its neighbor ``delta`` levels away.

        The active selection follows the moved layer. Returns ``False``
        and changes nothing when the target lies outside the stack.
        """
        if not self.is_ready:
            return False
        target = self._active + delta
        if not 0 <= target < len(self._layers):
            return False
        self.begin_edit()
        old = self._active
        self._layers[old], self._layers[target] = self._layers[target], self._layers[old]
        self._active = target
        self._touch()
        self.end_edit()
        for index in (old, target):
            self.content_changed.emit(index)
            self.visibility_changed.emit(index)
        self.active_changed.emit(target)
        return True

    # --- editing ----------------------------------------------------------------

    def paint_pixel(self, x: int, y: int, color: QColor) -> bool:
        """Paint one pixel of the active layer; ignored if it is hidden.

        Standalone calls form their own undo step; during a drag stroke
        the canvas keeps an outer :meth:`begin_edit` open so the whole
        stroke collapses into one step. With an active selection, cells
        outside it are silently skipped as well (see
        :meth:`set_selection`), and so are cells beyond the image bounds
        — guarding them here keeps Qt's raw out-of-range warning and a
        phantom dirty flag (an undo step that changes nothing) away from
        any caller. The return value reports whether the pixel was
        actually written.
        """
        if not self.is_ready or not self._layers[self._active].visible:
            return False
        if not 0 <= x < self.width or not 0 <= y < self.height:
            return False
        if self._selection is not None and (x, y) not in self._selection:
            return False
        self.begin_edit()
        self._layers[self._active].image.setPixelColor(x, y, color)
        self._touch()
        self.end_edit()
        self.content_changed.emit(self._active)
        return True

    def clear(self, index: int) -> None:
        """Make the layer at ``index`` fully transparent again."""
        if not self.is_ready:
            return
        self.begin_edit()
        self._layers[index].image.fill(Qt.GlobalColor.transparent)
        self._touch()
        self.end_edit()
        self.content_changed.emit(index)

    def merge_down(self, index: int) -> bool:
        """Composite the layer onto the one below and clear it.

        Returns ``False`` (and changes nothing) for the bottommost layer.
        """
        if not self.is_ready or index <= 0:
            return False
        self.begin_edit()
        painter = QPainter(self._layers[index - 1].image)
        painter.drawImage(0, 0, self._layers[index].image)
        painter.end()
        self._layers[index].image.fill(Qt.GlobalColor.transparent)
        self._touch()
        self.end_edit()
        self.content_changed.emit(index - 1)
        self.content_changed.emit(index)
        return True

    def rotate_active_layer(self, clockwise: bool) -> bool:
        """Rotate the active layer's content by 90°; one undoable step.

        Without a selection the whole layer turns around the image center;
        on non-square images the rotated content no longer fits the frame,
        so pixels landing outside it are dropped. With an active selection
        only its cells take part: they spin in place around the center of
        the selection's bounding box, cells inside that box but outside
        the selection read as transparent, and vacated selected cells
        become transparent again — revealing the layers below just like a
        Move-tool drag (see ``pixelpaint.canvas``). Works on hidden
        layers too, like clearing and merging. Returns ``False`` without
        an undo entry when nothing would change.
        """
        if not self.is_ready:
            return False
        image = self._layers[self._active].image
        selection = self._selection
        if selection is None:
            x0 = y0 = 0
            box_w, box_h = self.width, self.height
            targets: Iterable[tuple[int, int]] = (
                (col, row) for row in range(self.height) for col in range(self.width)
            )
        else:
            cols = [col for col, _ in selection]
            rows = [row for _, row in selection]
            x0, y0 = min(cols), min(rows)
            box_w, box_h = max(cols) - x0 + 1, max(rows) - y0 + 1
            targets = selection
        # The rotated content occupies a box of swapped dimensions around
        # the same center; an odd size difference floors toward the origin.
        dx0 = x0 + (box_w - box_h) // 2
        dy0 = y0 + (box_h - box_w) // 2
        transparent = QColor(Qt.GlobalColor.transparent)
        changes: list[tuple[int, int, QColor]] = []
        for tx, ty in targets:
            # Inverse map the target cell back to its source inside the
            # rotated box (column/row offsets of a swapped-size h×w box).
            col, row = tx - dx0, ty - dy0
            if 0 <= col < box_h and 0 <= row < box_w:
                if clockwise:
                    sx, sy = x0 + row, y0 + box_h - 1 - col
                else:
                    sx, sy = x0 + box_w - 1 - row, y0 + col
                color = (
                    image.pixelColor(sx, sy)
                    if selection is None or (sx, sy) in selection
                    else transparent
                )
            else:
                color = transparent
            if image.pixelColor(tx, ty) != color:
                changes.append((tx, ty, color))
        if not changes:
            return False  # rotation changes nothing -> no empty undo entry
        self.begin_edit()
        for tx, ty, color in changes:
            image.setPixelColor(tx, ty, color)
        self._touch()
        self.end_edit()
        self.content_changed.emit(self._active)
        return True

    def flip_active_layer(self, horizontal: bool) -> bool:
        """Mirror the active layer's content; one undoable step.

        ``horizontal`` mirrors left↔right at the vertical center line,
        otherwise top↔bottom at the horizontal one — the image size never
        changes. Without a selection the whole layer takes part; with an
        active selection only its cells do, mirroring in place inside the
        selection's bounding box exactly like ``rotate_active_layer``:
        cells inside the box but outside the selection read as
        transparent and vacated selected cells become transparent again.
        Works on hidden layers too, like clearing and rotating. Returns
        ``False`` without an undo entry when nothing would change (e.g.
        content that is already symmetric across the axis).
        """
        if not self.is_ready:
            return False
        image = self._layers[self._active].image
        selection = self._selection
        if selection is None:
            x0, y0 = 0, 0
            box_w, box_h = self.width, self.height
            targets: Iterable[tuple[int, int]] = (
                (col, row) for row in range(self.height) for col in range(self.width)
            )
        else:
            cols = [col for col, _ in selection]
            rows = [row for _, row in selection]
            x0, y0 = min(cols), min(rows)
            box_w, box_h = max(cols) - x0 + 1, max(rows) - y0 + 1
            targets = selection
        transparent = QColor(Qt.GlobalColor.transparent)
        changes: list[tuple[int, int, QColor]] = []
        for tx, ty in targets:
            # Source cell across the box's center line on one axis; the
            # other coordinate carries over unchanged.
            if horizontal:
                sx, sy = x0 + box_w - 1 - (tx - x0), ty
            else:
                sx, sy = tx, y0 + box_h - 1 - (ty - y0)
            color = (
                image.pixelColor(sx, sy)
                if selection is None or (sx, sy) in selection
                else transparent
            )
            if image.pixelColor(tx, ty) != color:
                changes.append((tx, ty, color))
        if not changes:
            return False  # already symmetric -> no empty undo entry
        self.begin_edit()
        for tx, ty, color in changes:
            image.setPixelColor(tx, ty, color)
        self._touch()
        self.end_edit()
        self.content_changed.emit(self._active)
        return True

    def set_visible(self, index: int, visible: bool) -> None:
        """Show or hide the layer at ``index``."""
        if not self.is_ready or self._layers[index].visible == visible:
            return
        self.begin_edit()
        self._layers[index].visible = visible
        self._touch()
        self.end_edit()
        self.visibility_changed.emit(index)

    # --- undo / redo -----------------------------------------------------------

    @property
    def can_undo(self) -> bool:
        """Whether there is an edit to revert with :meth:`undo`."""
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        """Whether there is an undone edit to re-apply with :meth:`redo`."""
        return bool(self._redo)

    def begin_edit(self) -> None:
        """Start one undoable operation, remembering the current state.

        Nestable: only the outermost :meth:`begin_edit` records a snapshot
        and only the matching :meth:`end_edit` commits it, so a whole drag
        stroke (or an atomic op nested inside one) becomes a single undo
        step. The recorded state is kept only when something actually
        changed (:meth:`_touch`); otherwise it is discarded.
        """
        if not self._in_edit:
            self._pending = self._snapshot() if self.is_ready else None
            self._in_edit = True
            self._dirty = False
        self._edit_depth += 1

    def _touch(self) -> None:
        """Mark the running operation as having changed the document."""
        self._dirty = True

    def end_edit(self) -> None:
        """Close one nesting level; commits when the outermost closes."""
        if not self._in_edit or self._edit_depth == 0:
            return
        self._edit_depth -= 1
        if self._edit_depth > 0:
            return
        if self._dirty and self._pending is not None:
            self._undo.append(self._pending)
            del self._undo[:-HISTORY_LIMIT]  # keep only the newest entries
            self._redo.clear()
            self.history_changed.emit()
        self._pending = None
        self._in_edit = False
        self._dirty = False

    def undo(self) -> bool:
        """Revert the most recent edit; returns whether anything happened."""
        if not self._undo:
            return False
        self._abort_pending()
        self._redo.append(self._snapshot())
        del self._redo[:-HISTORY_LIMIT]
        self._restore(self._undo.pop())
        self.history_changed.emit()
        return True

    def redo(self) -> bool:
        """Re-apply the most recently undone edit, if any."""
        if not self._redo:
            return False
        self._abort_pending()
        self._undo.append(self._snapshot())
        del self._undo[:-HISTORY_LIMIT]
        self._restore(self._redo.pop())
        self.history_changed.emit()
        return True

    def clear_history(self) -> None:
        """Drop all undo/redo information (new document, loaded file)."""
        self._abort_pending()
        if self._undo or self._redo:
            self._undo.clear()
            self._redo.clear()
            self.history_changed.emit()

    def _abort_pending(self) -> None:
        """Throw away an uncommitted operation without recording it."""
        self._pending = None
        self._in_edit = False
        self._dirty = False
        self._edit_depth = 0

    def _snapshot(self) -> _Snapshot:
        """The current document state as an immutable record.

        Each image is wrapped in a fresh ``QImage`` sharing its data
        (cheap, copy-on-write): the next write through ``setPixelColor``
        or ``QPainter`` detaches it, keeping this snapshot's pixels intact.
        Merely aliasing ``layer.image`` would not detach in PySide6.
        """
        return _Snapshot(
            width=self.width,
            height=self.height,
            active_index=self._active,
            layers=tuple(
                (QImage(layer.image), layer.visible) for layer in self._layers
            ),
        )

    def _restore(self, snapshot: _Snapshot) -> None:
        """Make the live stack look exactly like ``snapshot``."""
        self._layers = []
        for image, visible in snapshot.layers:
            layer = Layer(snapshot.width, snapshot.height)
            layer.image = image
            layer.visible = visible
            self._layers.append(layer)
        self._active = snapshot.active_index
        self.reset.emit()
        self.active_changed.emit(self._active)
