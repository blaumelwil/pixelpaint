"""The application's main window."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QFontDatabase,
    QFontMetrics,
    QKeySequence,
    QPalette,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from pixelpaint import fileformat
from pixelpaint.canvas import (
    CanvasWidget,
    EraserShape,
    MirrorMode,
    MIRROR_MODE_CYCLE,
    OVAL_ROTATION_STEP,
    RADIAL_ROTATION_STEP,
    RECT_ROUNDING_MAX,
    RECT_ROTATION_STEP,
    REPLACE_STRENGTH_MAX,
    SELECT_ROTATION_STEP,
    WAND_STRENGTH_MAX,
)
from pixelpaint.pattern_panel import PatternPanelWidget
from pixelpaint.icons import (
    make_flip_icon,
    make_mirror_icon,
    make_rotate_icon,
    make_tool_icon,
)
from pixelpaint.tools import DrawTool, TOOLS
from pixelpaint.color_palette import ColorPaletteWidget
from pixelpaint.layer_panel import LayerPanelWidget
from pixelpaint.new_dialog import NewImageDialog


class MainWindow(QMainWindow):
    """Top-level window of PixelPaint.

    Resizable by the user; close, minimize and maximize buttons are provided
    by the standard window decorations.
    """

    def __init__(self, width: int, height: int) -> None:
        super().__init__()
        self.setWindowTitle("PixelPaint")
        self.resize(width, height)

        #: Path of the loaded/saved project file, or ``None`` for untitled.
        self._file_path: str | None = None
        #: Fingerprint of the layer stack as last written to (or read from)
        #: :attr:`_file_path`; ``None`` while no file is associated.
        self._saved_fingerprint: bytes | None = None

        #: The drawing area shown in the middle of the window.
        self.canvas = CanvasWidget(self)
        self.setCentralWidget(self.canvas)

        #: The color palette docked on the right; source of the current colors.
        self.palette = ColorPaletteWidget(self)
        self.foreground_color = self.palette.foreground_color
        self.background_color = self.palette.background_color
        self.palette.foreground_changed.connect(self._on_foreground_changed)
        self.palette.background_changed.connect(self._on_background_changed)
        self.palette.foreground_changed.connect(self.canvas.set_foreground_color)
        self.palette.background_changed.connect(self.canvas.set_background_color)
        # The eyedropper feeds its sampled colors back through the palette,
        # so canvas colors, pattern icons and hex readouts all stay in sync.
        self.canvas.color_picked.connect(self._on_color_picked)

        #: The paint patterns shown below the palette; source of the
        #: canvas' stroke texture and the "Keep background" state.
        self.patterns = PatternPanelWidget(self)
        self.palette.foreground_changed.connect(self.patterns.set_foreground_color)
        self.palette.background_changed.connect(self.patterns.set_background_color)
        self.patterns.pattern_changed.connect(self.canvas.set_pattern)
        self.patterns.keep_background_changed.connect(self.canvas.set_keep_background)
        # Icons start out showing the palette's current colors.
        self.patterns.set_foreground_color(self.palette.foreground_color)
        self.patterns.set_background_color(self.palette.background_color)

        #: The layer panel below the palette; edits the canvas layer stack.
        self.layer_panel = LayerPanelWidget(self.canvas.layers, self)

        right_side = QWidget(self)
        right_layout = QVBoxLayout(right_side)
        right_layout.addWidget(self.palette)
        right_layout.addWidget(self.patterns)
        right_layout.addStretch(1)
        right_layout.addWidget(self.layer_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)

        palette_dock = QDockWidget("Palette", self)
        palette_dock.setWidget(right_side)
        palette_dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, palette_dock)

        # Make the swap shortcut work regardless of which widget has focus.
        self.addAction(self.palette.swap_action)

        # Layer switching with the arrow keys, independent of widget focus.
        act_layer_up = QAction("Layer Up", self)
        act_layer_up.setShortcut(QKeySequence(Qt.Key.Key_Up))
        act_layer_up.setStatusTip("Activate the layer above the current one")
        act_layer_up.triggered.connect(self.canvas.layers.raise_active)
        self.addAction(act_layer_up)

        act_layer_down = QAction("Layer Down", self)
        act_layer_down.setShortcut(QKeySequence(Qt.Key.Key_Down))
        act_layer_down.setStatusTip("Activate the layer below the current one")
        act_layer_down.triggered.connect(self.canvas.layers.lower_active)
        self.addAction(act_layer_down)

        act_move_up = QAction("Move Layer Up", self)
        act_move_up.setShortcut(
            QKeySequence(Qt.KeyboardModifier.ControlModifier | Qt.Key.Key_Up)
        )
        act_move_up.setStatusTip("Move the active layer up in the stack")
        act_move_up.triggered.connect(lambda: self.canvas.layers.move_active(+1))
        self.addAction(act_move_up)

        act_move_down = QAction("Move Layer Down", self)
        act_move_down.setShortcut(
            QKeySequence(Qt.KeyboardModifier.ControlModifier | Qt.Key.Key_Down)
        )
        act_move_down.setStatusTip("Move the active layer down in the stack")
        act_move_down.triggered.connect(lambda: self.canvas.layers.move_active(-1))
        self.addAction(act_move_down)

        # Layer rotation: one-shot commands whose shortcuts work from any
        # focus; _create_toolbar turns the same actions into toolbar buttons.
        self._act_rotate_ccw = QAction("Rotate Layer Counterclockwise", self)
        self._act_rotate_ccw.setShortcut(
            QKeySequence(Qt.KeyboardModifier.AltModifier | Qt.Key.Key_Left)
        )
        self._act_rotate_ccw.setStatusTip(
            "Rotate the active layer 90° counterclockwise — with a "
            "selection, only its cells spin inside their bounding box"
        )
        self._act_rotate_ccw.triggered.connect(
            lambda: self.canvas.layers.rotate_active_layer(clockwise=False)
        )
        self.addAction(self._act_rotate_ccw)

        self._act_rotate_cw = QAction("Rotate Layer Clockwise", self)
        self._act_rotate_cw.setShortcut(
            QKeySequence(Qt.KeyboardModifier.AltModifier | Qt.Key.Key_Right)
        )
        self._act_rotate_cw.setStatusTip(
            "Rotate the active layer 90° clockwise — with a selection, "
            "only its cells spin inside their bounding box"
        )
        self._act_rotate_cw.triggered.connect(
            lambda: self.canvas.layers.rotate_active_layer(clockwise=True)
        )
        self.addAction(self._act_rotate_cw)

        # Layer mirroring: same one-shot pattern as the rotations above.
        self._act_flip_h = QAction("Mirror Layer Horizontally", self)
        self._act_flip_h.setShortcut(
            QKeySequence(Qt.KeyboardModifier.AltModifier | Qt.Key.Key_H)
        )
        self._act_flip_h.setStatusTip(
            "Mirror the active layer left↔right — with a selection, only "
            "its cells flip inside their bounding box"
        )
        self._act_flip_h.triggered.connect(
            lambda: self.canvas.layers.flip_active_layer(horizontal=True)
        )
        self.addAction(self._act_flip_h)

        self._act_flip_v = QAction("Mirror Layer Vertically", self)
        self._act_flip_v.setShortcut(
            QKeySequence(Qt.KeyboardModifier.AltModifier | Qt.Key.Key_V)
        )
        self._act_flip_v.setStatusTip(
            "Mirror the active layer top↔bottom — with a selection, only "
            "its cells flip inside their bounding box"
        )
        self._act_flip_v.triggered.connect(
            lambda: self.canvas.layers.flip_active_layer(horizontal=False)
        )
        self.addAction(self._act_flip_v)

        self._create_file_menu()
        self._create_edit_menu()
        self._create_view_menu()
        self._create_toolbar()

    def _on_foreground_changed(self, color: QColor) -> None:
        self.foreground_color = color

    def _on_background_changed(self, color: QColor) -> None:
        self.background_color = color

    def closeEvent(self, event) -> None:
        """Ask for confirmation before quitting with unsaved content.

        The prompt appears once pixels were painted, but is skipped when
        the file on disk still matches the canvas exactly (saved and
        nothing added or removed since).
        """
        if self.canvas.layers.has_painted_pixels and not self._is_saved_current():
            answer = QMessageBox.question(
                self,
                "PixelPaint",
                "Do you really want to quit?",
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Ok:
                event.ignore()
                return
        super().closeEvent(event)

    def _is_saved_current(self) -> bool:
        """Whether the image was saved and no pixel changed since then."""
        return (
            self._file_path is not None
            and self._saved_fingerprint == fileformat.content_fingerprint(
                self.canvas.layers
            )
        )

    def _create_file_menu(self) -> None:
        """Build the File menu."""
        act_new = QAction("&New...", self)
        act_new.setShortcut(QKeySequence.New)
        act_new.setStatusTip("Create a new image")
        act_new.triggered.connect(self._on_new_file)

        act_open = QAction("&Open...", self)
        act_open.setShortcut(QKeySequence.Open)
        act_open.setStatusTip("Open an existing project")
        act_open.triggered.connect(self._on_open_file)

        act_import = QAction("&Import...", self)
        act_import.setShortcut(QKeySequence("Ctrl+I"))
        act_import.setStatusTip("Import an image file as a new project")
        act_import.triggered.connect(self._on_import_file)

        act_save = QAction("&Save", self)
        act_save.setShortcut(QKeySequence.Save)
        act_save.setStatusTip("Save the image as a .ppaint project file")
        act_save.triggered.connect(self._on_save_file)

        act_export = QAction("&Export PNG...", self)
        act_export.setShortcut(QKeySequence("Ctrl+Shift+E"))
        act_export.setStatusTip("Export the flattened image as a PNG file")
        act_export.triggered.connect(self._on_export_png)

        act_exit = QAction("E&xit", self)
        act_exit.setShortcut(QKeySequence.Quit)
        act_exit.setStatusTip("Quit PixelPaint")
        act_exit.triggered.connect(self.close)

        menu = self.menuBar().addMenu("&File")
        menu.addAction(act_new)
        menu.addAction(act_open)
        menu.addAction(act_import)
        menu.addAction(act_save)
        menu.addAction(act_export)
        menu.addSeparator()
        menu.addAction(act_exit)

    def _create_edit_menu(self) -> None:
        """Build the Edit menu with undo/redo and selection operations.

        Cut/Copy act on the selected cells of the active layer, Paste
        places the clipboard content under the cursor (see
        :meth:`CanvasWidget.paste_clipboard`). The selection items are
        grayed out while they make no sense — Cut/Copy/Invert/Clear
        without a selection, Paste without copied content. Note that a
        window-level Ctrl+C reaches the canvas even when text is focused
        in the hex fields — but only while a pixel selection is active,
        since disabled actions consume no key.
        """
        self._act_undo = QAction("&Undo", self)
        self._act_undo.setShortcut(QKeySequence.Undo)
        self._act_undo.setStatusTip("Revert the most recent edit")
        self._act_undo.triggered.connect(self.canvas.layers.undo)

        self._act_redo = QAction("&Redo", self)
        self._act_redo.setShortcut(QKeySequence.Redo)
        self._act_redo.setStatusTip("Re-apply the most recently undone edit")
        self._act_redo.triggered.connect(self.canvas.layers.redo)

        self._act_cancel = QAction("Cancel", self)
        self._act_cancel.setShortcut(QKeySequence(Qt.Key.Key_Escape))
        self._act_cancel.setStatusTip(
            "Abort a running selection drag or paste placement, "
            "or clear the selection"
        )
        self._act_cancel.triggered.connect(self.canvas.handle_escape)

        self._act_cut = QAction("Cu&t", self)
        self._act_cut.setShortcut(QKeySequence.Cut)
        self._act_cut.setStatusTip(
            "Copy the selected area and erase it from the active layer"
        )
        self._act_cut.triggered.connect(self._on_cut_selection)

        self._act_copy = QAction("&Copy", self)
        self._act_copy.setShortcut(QKeySequence.Copy)
        self._act_copy.setStatusTip("Copy the selected area of the active layer")
        self._act_copy.triggered.connect(self._on_copy_selection)

        self._act_paste = QAction("&Paste", self)
        self._act_paste.setShortcut(QKeySequence.Paste)
        self._act_paste.setStatusTip(
            "Place the copied area under the cursor — click to commit, "
            "right-click or Esc to cancel"
        )
        self._act_paste.triggered.connect(self.canvas.paste_clipboard)

        self._act_select_all = QAction("Select &All Pixels", self)
        self._act_select_all.setShortcut(QKeySequence.SelectAll)  # Ctrl+A
        self._act_select_all.setStatusTip(
            "Select every painted pixel of the active layer"
        )
        self._act_select_all.triggered.connect(self.canvas.select_layer_pixels)

        self._act_invert = QAction("Invert &Selection", self)
        self._act_invert.setShortcut(QKeySequence("Ctrl+Shift+I"))
        self._act_invert.setStatusTip(
            "Select every cell that was not selected, and vice versa"
        )
        self._act_invert.triggered.connect(self.canvas.invert_selection)

        self._act_clear_sel = QAction("C&lear Selection", self)
        self._act_clear_sel.setShortcut(QKeySequence("Ctrl+Shift+A"))
        self._act_clear_sel.setStatusTip("Deselect everything (or press Esc)")
        self._act_clear_sel.triggered.connect(self.canvas.clear_selection)

        menu = self.menuBar().addMenu("&Edit")
        menu.addAction(self._act_undo)
        menu.addAction(self._act_redo)
        menu.addSeparator()
        menu.addAction(self._act_cut)
        menu.addAction(self._act_copy)
        menu.addAction(self._act_paste)
        menu.addSeparator()
        menu.addAction(self._act_select_all)
        menu.addAction(self._act_invert)
        menu.addAction(self._act_clear_sel)
        menu.addSeparator()
        menu.addAction(self._act_cancel)

        # Keep the items grayed out whenever there is nothing to (re)do.
        self.canvas.layers.history_changed.connect(self._update_history_actions)
        self._update_history_actions()

        # And likewise the selection items, on every selection change;
        # clipboard availability is refreshed by the copy/cut handlers.
        self.canvas.layers.selection_changed.connect(
            self._update_selection_actions
        )
        self._update_selection_actions()

    def _update_history_actions(self) -> None:
        """Enable Undo/Redo according to the layer stack's history state."""
        layers = self.canvas.layers
        self._act_undo.setEnabled(layers.can_undo)
        self._act_redo.setEnabled(layers.can_redo)

    def _update_selection_actions(self) -> None:
        """Enable the Edit menu's selection items for the current state."""
        has_selection = self.canvas.selection is not None
        for action in (
            self._act_cut,
            self._act_copy,
            self._act_invert,
            self._act_clear_sel,
        ):
            action.setEnabled(has_selection)
        self._act_paste.setEnabled(self.canvas.has_clipboard)

    def _on_cut_selection(self) -> None:
        """Cut the selection to the clipboard and refresh menu states."""
        self.canvas.cut_selection()
        self._update_selection_actions()

    def _on_copy_selection(self) -> None:
        """Copy the selection to the clipboard and refresh menu states."""
        self.canvas.copy_selection()
        self._update_selection_actions()

    def _create_view_menu(self) -> None:
        """Build the View menu."""
        act_grid = QAction("Show &Grid", self)
        act_grid.setCheckable(True)
        act_grid.setChecked(True)
        act_grid.setStatusTip("Show or hide the pixel grid on the canvas")
        act_grid.toggled.connect(self.canvas.set_grid_visible)

        menu = self.menuBar().addMenu("&View")
        menu.addAction(act_grid)

    def _create_toolbar(self) -> None:
        """Build the toolbar with cursor readout, mirror modes and tools.

        The leftmost field shows the hovered cell's ``column : row``
        coordinates (1-based, matching the grid axis numbers). Five
        exclusive checkable buttons then pick how strokes are mirrored;
        the crossed-circle button turns mirroring off again. ``M`` /
        ``Shift+M`` cycle through the modes in both directions,
        independent of widget focus. To their right sit the drawing tools
        (see :mod:`pixelpaint.tools`), also mutually exclusive and each
        with its own shortcut; behind a final separator four one-shot
        buttons rotate the active layer 90° counterclockwise/clockwise
        (same actions as ``Alt+←`` / ``Alt+→``, see
        :meth:`pixelpaint.layers.LayerStack.rotate_active_layer`) and
        mirror it horizontally/vertically (``Alt+H`` / ``Alt+V``, see
        :meth:`pixelpaint.layers.LayerStack.flip_active_layer`). Every
        button shows a white pixel-art PNG icon from
        :mod:`pixelpaint.icons`, tinted to the palette's button-text
        color, so all icons share one size and style — and adapt to
        light or dark themes.
        """
        entries = (
            (MirrorMode.NONE, "No Mirror", "Paint without mirroring"),
            (
                MirrorMode.HORIZONTAL,
                "Mirror Horizontal",
                "Mirror painting left ↔ right at the vertical center line",
            ),
            (
                MirrorMode.VERTICAL,
                "Mirror Vertical",
                "Mirror painting top ↔ bottom at the horizontal center line",
            ),
            (
                MirrorMode.BOTH,
                "Mirror Both Axes",
                "Mirror painting to all four quadrants at once",
            ),
            (
                MirrorMode.DIAGONAL_45,
                "Mirror 45°",
                "Mandala symmetry: both axes plus both diagonals, eight copies in all",
            ),
        )

        toolbar = QToolBar("Tools", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        # One flat tone for every drawn icon; follows the theme's button text.
        icon_color = QApplication.palette().color(QPalette.ColorRole.ButtonText)

        # Leftmost readout: the hovered cell as "column : row" (1-based,
        # matching the grid axis numbers). Monospaced and pre-sized for
        # three-digit coordinates so nothing jitters while moving.
        coord_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self._coord_label = QLabel(self)
        self._coord_label.setFont(coord_font)
        self._coord_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        #: Base readout width, plus the extra reserved for the color picker's
        #: ``#RRGGBB`` hover suffix (kept out of the base so the toolbar
        #: never grows while other tools are active).
        self._coord_base_width = (
            QFontMetrics(coord_font).horizontalAdvance("888 : 888") + 12
        )
        self._coord_hex_width = QFontMetrics(coord_font).horizontalAdvance(" #RRGGBB")
        self._coord_label.setMinimumWidth(self._coord_base_width)
        self._coord_label.setToolTip("Cursor cell — column : row")
        toolbar.addWidget(self._coord_label)

        #: Live readout of the active tool's adjustable settings (area size
        #: and shape, spray density, blur strength, …), refreshed by
        #: :meth:`_update_tool_options`. Pre-sized for the longest possible
        #: text so the toolbar buttons never shift when it changes.
        self._tool_options_label = QLabel(self)
        self._tool_options_label.setMinimumWidth(
            QFontMetrics(self.font()).horizontalAdvance(
                "Rectangle: round 9 · 345° · outline"
            )
            + 12
        )
        toolbar.addWidget(self._tool_options_label)
        self._update_tool_options()  # start out showing the pencil
        toolbar.addSeparator()

        group = QActionGroup(self)
        group.setExclusive(True)

        #: Toolbar action per mirror mode, for cycling and tests.
        self._mirror_actions: dict[MirrorMode, QAction] = {}
        for mode, name, tip in entries:
            # The name text stays hidden (icon-only buttons) but keeps the
            # action accessible to screen readers and assistive tooling.
            action = QAction(make_mirror_icon(mode, icon_color), name, self)
            action.setToolTip(tip)
            action.setStatusTip(tip)
            action.setCheckable(True)
            action.setActionGroup(group)
            action.triggered.connect(
                lambda _, mode=mode: self.canvas.set_mirror_mode(mode)
            )
            toolbar.addAction(action)
            self._mirror_actions[mode] = action

        # Drawing tools to the right of the mirror modes, built from the
        # TOOLS table; a separate exclusive group so tool selection never
        # interferes with the mirror buttons.
        toolbar.addSeparator()
        tool_group = QActionGroup(self)
        tool_group.setExclusive(True)

        #: Toolbar action per drawing tool, for tests and future tools.
        self._tool_actions: dict[DrawTool, QAction] = {}
        for tool, name, shortcut, tip in TOOLS:
            # Name text hidden by the icon-only style, kept for accessibility.
            action = QAction(make_tool_icon(tool, icon_color), name, self)
            action.setToolTip(f"{name} — {tip}")
            action.setStatusTip(tip)
            action.setCheckable(True)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            action.setActionGroup(tool_group)
            action.triggered.connect(
                lambda _, tool=tool: self._select_tool(tool)
            )
            toolbar.addAction(action)
            self._tool_actions[tool] = action
            # Register on the window so the shortcut works from any focus.
            self.addAction(action)

        self._tool_actions[DrawTool.PENCIL].setChecked(True)

        # The layer-rotation and mirroring commands right of the drawing
        # tools: one-shot (non-checkable) buttons sharing the Alt+← / Alt+→
        # and Alt+H / Alt+V shortcut actions.
        toolbar.addSeparator()
        for icon, action in (
            (make_rotate_icon(False, icon_color), self._act_rotate_ccw),
            (make_rotate_icon(True, icon_color), self._act_rotate_cw),
            (make_flip_icon(True, icon_color), self._act_flip_h),
            (make_flip_icon(False, icon_color), self._act_flip_v),
        ):
            action.setIcon(icon)
            action.setToolTip(f"{action.text()} — {action.statusTip()}")
            toolbar.addAction(action)

        # Erase brush keys: ``1`` … ``9`` pick the area size, ``Tab``
        # toggles square/circle. They exist only while the eraser is
        # selected — disabled actions consume no key, so other tools
        # leave the digits free and Tab keeps its focus-traversal role.
        self._erase_actions: list[QAction] = []
        for size in range(1, 10):
            action = QAction(f"Erase Size {size}", self)
            action.setShortcut(QKeySequence(str(size)))
            action.setStatusTip(f"Erase a {size} cell area")
            action.setEnabled(False)
            action.triggered.connect(
                lambda _, size=size: self._set_erase_size(size)
            )
            self.addAction(action)
            self._erase_actions.append(action)

        act_shape = QAction("Toggle Erase Shape", self)
        act_shape.setShortcut(QKeySequence(Qt.Key.Key_Tab))
        act_shape.setStatusTip("Switch the erase area between square and circle")
        act_shape.setEnabled(False)
        act_shape.triggered.connect(self._toggle_erase_shape)
        self.addAction(act_shape)
        self._erase_actions.append(act_shape)

        # Brush footprint keys: ``1`` … ``9`` set the area size, ``Tab``
        # toggles square/circle — the eraser's mapping, but driving the
        # brush's own independent settings. Enabled only while the brush
        # is selected, so each digit drives exactly one tool at a time.
        self._brush_actions: list[QAction] = []
        for size in range(1, 10):
            action = QAction(f"Brush Size {size}", self)
            action.setShortcut(QKeySequence(str(size)))
            action.setStatusTip(f"Brush a {size} cell area")
            action.setEnabled(False)
            action.triggered.connect(
                lambda _, size=size: self._set_brush_size(size)
            )
            self.addAction(action)
            self._brush_actions.append(action)

        act_shape = QAction("Toggle Brush Shape", self)
        act_shape.setShortcut(QKeySequence(Qt.Key.Key_Tab))
        act_shape.setStatusTip("Switch the brush footprint between square and circle")
        act_shape.setEnabled(False)
        act_shape.triggered.connect(self._toggle_brush_shape)
        self.addAction(act_shape)
        self._brush_actions.append(act_shape)

        # Spray keys: ``1`` … ``9`` set the area size, ``Tab`` toggles
        # square/circle, and ``,`` / ``.`` step the dot density down/up —
        # enabled only while the spray tool is selected.
        self._spray_actions: list[QAction] = []
        for size in range(1, 10):
            action = QAction(f"Spray Size {size}", self)
            action.setShortcut(QKeySequence(str(size)))
            action.setStatusTip(f"Spray within a {size} cell area")
            action.setEnabled(False)
            action.triggered.connect(
                lambda _, size=size: self._set_spray_size(size)
            )
            self.addAction(action)
            self._spray_actions.append(action)

        act_shape = QAction("Toggle Spray Shape", self)
        act_shape.setShortcut(QKeySequence(Qt.Key.Key_Tab))
        act_shape.setStatusTip("Switch the spray area between square and circle")
        act_shape.setEnabled(False)
        act_shape.triggered.connect(self._toggle_spray_shape)
        self.addAction(act_shape)
        self._spray_actions.append(act_shape)

        act_density_down = QAction("Spray Density Down", self)
        act_density_down.setShortcut(QKeySequence(Qt.Key.Key_Comma))
        act_density_down.setStatusTip("Make the spray sparser (lower density)")
        act_density_down.setEnabled(False)
        act_density_down.triggered.connect(
            lambda: self._adjust_spray_density(-1)
        )
        self.addAction(act_density_down)
        self._spray_actions.append(act_density_down)

        act_density_up = QAction("Spray Density Up", self)
        act_density_up.setShortcut(QKeySequence(Qt.Key.Key_Period))
        act_density_up.setStatusTip("Make the spray denser (higher density)")
        act_density_up.setEnabled(False)
        act_density_up.triggered.connect(
            lambda: self._adjust_spray_density(+1)
        )
        self.addAction(act_density_up)
        self._spray_actions.append(act_density_up)

        # Blur footprint keys: ``1`` … ``9`` set the area size, ``Tab``
        # toggles square/circle — the eraser's mapping again, driving the
        # blur's own independent settings. Enabled only while the blur is
        # selected, so each digit drives exactly one tool at a time.
        self._blur_actions: list[QAction] = []
        for size in range(1, 10):
            action = QAction(f"Blur Size {size}", self)
            action.setShortcut(QKeySequence(str(size)))
            action.setStatusTip(f"Blur a {size} cell area")
            action.setEnabled(False)
            action.triggered.connect(
                lambda _, size=size: self._set_blur_size(size)
            )
            self.addAction(action)
            self._blur_actions.append(action)

        act_shape = QAction("Toggle Blur Shape", self)
        act_shape.setShortcut(QKeySequence(Qt.Key.Key_Tab))
        act_shape.setStatusTip("Switch the blur area between square and circle")
        act_shape.setEnabled(False)
        act_shape.triggered.connect(self._toggle_blur_shape)
        self.addAction(act_shape)
        self._blur_actions.append(act_shape)

        act_strength_down = QAction("Blur Strength Down", self)
        act_strength_down.setShortcut(QKeySequence(Qt.Key.Key_Comma))
        act_strength_down.setStatusTip("Make the blur gentler (lower strength)")
        act_strength_down.setEnabled(False)
        act_strength_down.triggered.connect(
            lambda: self._adjust_blur_strength(-1)
        )
        self.addAction(act_strength_down)
        self._blur_actions.append(act_strength_down)

        act_strength_up = QAction("Blur Strength Up", self)
        act_strength_up.setShortcut(QKeySequence(Qt.Key.Key_Period))
        act_strength_up.setStatusTip("Make the blur stronger (higher strength)")
        act_strength_up.setEnabled(False)
        act_strength_up.triggered.connect(
            lambda: self._adjust_blur_strength(+1)
        )
        self.addAction(act_strength_up)
        self._blur_actions.append(act_strength_up)

        # Rectangle shape keys: ``1`` … ``9`` set the corner rounding and
        # ``0`` restores sharp corners, ``,`` / ``.`` rotate by 15° around
        # the center, ``F`` toggles fill. Like the erase keys they work
        # only while the rectangle tool is selected, so the digits drive
        # exactly one tool at a time — and fire even mid-drag, reshaping
        # the live preview.
        self._rect_actions: list[QAction] = []
        for level in range(RECT_ROUNDING_MAX + 1):
            action = QAction(f"Rectangle Rounding {level}", self)
            action.setShortcut(QKeySequence(str(level)))
            if level == 0:
                tip = "Draw rectangles with sharp corners"
            else:
                tip = f"Round rectangle corners to level {level}"
            action.setStatusTip(tip)
            action.setEnabled(False)
            action.triggered.connect(
                lambda _, level=level: self._set_rectangle_rounding(level)
            )
            self.addAction(action)
            self._rect_actions.append(action)

        act_rotate_ccw = QAction("Rotate Rectangle Counterclockwise", self)
        act_rotate_ccw.setShortcut(QKeySequence(Qt.Key.Key_Comma))
        act_rotate_ccw.setStatusTip("Rotate the rectangle 15° counterclockwise")
        act_rotate_ccw.setEnabled(False)
        act_rotate_ccw.triggered.connect(
            lambda: self._rotate_rectangle(RECT_ROTATION_STEP)
        )
        self.addAction(act_rotate_ccw)
        self._rect_actions.append(act_rotate_ccw)

        act_rotate_cw = QAction("Rotate Rectangle Clockwise", self)
        act_rotate_cw.setShortcut(QKeySequence(Qt.Key.Key_Period))
        act_rotate_cw.setStatusTip("Rotate the rectangle 15° clockwise")
        act_rotate_cw.setEnabled(False)
        act_rotate_cw.triggered.connect(
            lambda: self._rotate_rectangle(-RECT_ROTATION_STEP)
        )
        self.addAction(act_rotate_cw)
        self._rect_actions.append(act_rotate_cw)

        act_fill = QAction("Toggle Rectangle Fill", self)
        act_fill.setShortcut(QKeySequence(Qt.Key.Key_F))
        act_fill.setStatusTip("Switch the rectangle between filled and outline-only")
        act_fill.setEnabled(False)
        act_fill.triggered.connect(self._toggle_rectangle_fill)
        self.addAction(act_fill)
        self._rect_actions.append(act_fill)

        # Oval shape keys: ``,`` / ``.`` rotate by 15° around the center and
        # ``F`` toggles fill — the same mapping as the rectangle's. Like the
        # erase and rectangle keys they work only while the oval tool is
        # selected (disabled actions consume no key), and fire even mid-drag,
        # reshaping the live preview. Shift for a perfect circle needs no
        # action: it is read off the mouse events themselves.
        self._oval_actions: list[QAction] = []

        act_rotate_ccw = QAction("Rotate Oval Counterclockwise", self)
        act_rotate_ccw.setShortcut(QKeySequence(Qt.Key.Key_Comma))
        act_rotate_ccw.setStatusTip("Rotate the oval 15° counterclockwise")
        act_rotate_ccw.setEnabled(False)
        act_rotate_ccw.triggered.connect(
            lambda: self._rotate_oval(OVAL_ROTATION_STEP)
        )
        self.addAction(act_rotate_ccw)
        self._oval_actions.append(act_rotate_ccw)

        act_rotate_cw = QAction("Rotate Oval Clockwise", self)
        act_rotate_cw.setShortcut(QKeySequence(Qt.Key.Key_Period))
        act_rotate_cw.setStatusTip("Rotate the oval 15° clockwise")
        act_rotate_cw.setEnabled(False)
        act_rotate_cw.triggered.connect(
            lambda: self._rotate_oval(-OVAL_ROTATION_STEP)
        )
        self.addAction(act_rotate_cw)
        self._oval_actions.append(act_rotate_cw)

        act_fill = QAction("Toggle Oval Fill", self)
        act_fill.setShortcut(QKeySequence(Qt.Key.Key_F))
        act_fill.setStatusTip("Switch the oval between filled and outline-only")
        act_fill.setEnabled(False)
        act_fill.triggered.connect(self._toggle_oval_fill)
        self.addAction(act_fill)
        self._oval_actions.append(act_fill)

        # Gradient mode key: ``F`` switches between smooth blending and the
        # two-color Bayer dither, like the other tools' shape keys only
        # while the gradient tool is selected (disabled actions consume no
        # key) — and fires even mid-drag, restyling the live preview. Shift
        # for 45° steps needs no action: it is read off the mouse events.
        self._gradient_actions: list[QAction] = []

        act_pattern = QAction("Toggle Gradient Pattern", self)
        act_pattern.setShortcut(QKeySequence(Qt.Key.Key_F))
        act_pattern.setStatusTip(
            "Switch the gradient between smooth and dithered fg/bg only"
        )
        act_pattern.setEnabled(False)
        act_pattern.triggered.connect(self._toggle_gradient_pattern)
        self.addAction(act_pattern)
        self._gradient_actions.append(act_pattern)

        # Radial gradient mode key: ``F`` again switches smooth blending
        # and the two-color Bayer dither — a separate action from the
        # linear gradient's, enabled only while the radial tool is chosen,
        # so one F drives exactly one tool (as with rectangle/oval fill).
        self._radial_actions: list[QAction] = []

        act_pattern = QAction("Toggle Radial Gradient Pattern", self)
        act_pattern.setShortcut(QKeySequence(Qt.Key.Key_F))
        act_pattern.setStatusTip(
            "Switch the radial gradient between smooth and dithered fg/bg only"
        )
        act_pattern.setEnabled(False)
        act_pattern.triggered.connect(self._toggle_radial_pattern)
        self.addAction(act_pattern)
        self._radial_actions.append(act_pattern)

        # Radial rotation keys: ``,`` / ``.`` turn the ellipse and its ramp
        # contours by 15° around the center — the same mapping as the
        # oval's, enabled only while the radial tool is selected so one key
        # drives exactly one tool, and firing even mid-drag to restyle the
        # live preview.
        act_rotate_ccw = QAction("Rotate Radial Gradient Counterclockwise", self)
        act_rotate_ccw.setShortcut(QKeySequence(Qt.Key.Key_Comma))
        act_rotate_ccw.setStatusTip(
            "Rotate the radial gradient 15° counterclockwise"
        )
        act_rotate_ccw.setEnabled(False)
        act_rotate_ccw.triggered.connect(
            lambda: self._rotate_radial(RADIAL_ROTATION_STEP)
        )
        self.addAction(act_rotate_ccw)
        self._radial_actions.append(act_rotate_ccw)

        act_rotate_cw = QAction("Rotate Radial Gradient Clockwise", self)
        act_rotate_cw.setShortcut(QKeySequence(Qt.Key.Key_Period))
        act_rotate_cw.setStatusTip("Rotate the radial gradient 15° clockwise")
        act_rotate_cw.setEnabled(False)
        act_rotate_cw.triggered.connect(
            lambda: self._rotate_radial(-RADIAL_ROTATION_STEP)
        )
        self.addAction(act_rotate_cw)
        self._radial_actions.append(act_rotate_cw)

        # Selection shape keys: ``,`` / ``.`` rotate the rectangle being
        # dragged by 15° around its center — the same mapping as the
        # rectangle's and oval's. Like all per-tool keys they work only
        # while the select tool is chosen (disabled actions consume no
        # key), and fire even mid-drag, reshaping the live preview.
        self._select_actions: list[QAction] = []

        act_rotate_ccw = QAction("Rotate Selection Counterclockwise", self)
        act_rotate_ccw.setShortcut(QKeySequence(Qt.Key.Key_Comma))
        act_rotate_ccw.setStatusTip("Rotate the selection 15° counterclockwise")
        act_rotate_ccw.setEnabled(False)
        act_rotate_ccw.triggered.connect(
            lambda: self.canvas.rotate_selection(SELECT_ROTATION_STEP)
        )
        self.addAction(act_rotate_ccw)
        self._select_actions.append(act_rotate_ccw)

        act_rotate_cw = QAction("Rotate Selection Clockwise", self)
        act_rotate_cw.setShortcut(QKeySequence(Qt.Key.Key_Period))
        act_rotate_cw.setStatusTip("Rotate the selection 15° clockwise")
        act_rotate_cw.setEnabled(False)
        act_rotate_cw.triggered.connect(
            lambda: self.canvas.rotate_selection(-SELECT_ROTATION_STEP)
        )
        self.addAction(act_rotate_cw)
        self._select_actions.append(act_rotate_cw)

        # Color select (wand) strength keys: ``0`` … ``9`` widen the color
        # tolerance of the clicked area — 0 selects only exactly equal
        # colors, every higher level accepts more different ones and grows
        # the selected region. Like all per-tool keys they work only while
        # the wand is selected (disabled actions consume no key), so the
        # digits drive exactly one tool at a time.
        self._wand_actions: list[QAction] = []
        for level in range(WAND_STRENGTH_MAX + 1):
            action = QAction(f"Wand Strength {level}", self)
            action.setShortcut(QKeySequence(str(level)))
            if level == 0:
                tip = "Select only colors exactly equal to the clicked one"
            else:
                tip = f"Widen the color selection to strength {level}"
            action.setStatusTip(tip)
            action.setEnabled(False)
            action.triggered.connect(
                lambda _, level=level: self._set_wand_strength(level)
            )
            self.addAction(action)
            self._wand_actions.append(action)

        # Color replace strength keys: ``0`` … ``9`` widen the color swap —
        # 0 replaces only exactly equal colors, every higher level also
        # shades further from the clicked one. Enabled only while the color
        # replace tool is selected, so digits drive one tool at a time.
        self._replace_actions: list[QAction] = []
        for level in range(REPLACE_STRENGTH_MAX + 1):
            action = QAction(f"Replace Strength {level}", self)
            action.setShortcut(QKeySequence(str(level)))
            if level == 0:
                tip = "Replace only colors exactly equal to the clicked one"
            else:
                tip = f"Widen the color replacement to strength {level}"
            action.setStatusTip(tip)
            action.setEnabled(False)
            action.triggered.connect(
                lambda _, level=level: self._set_replace_strength(level)
            )
            self.addAction(action)
            self._replace_actions.append(action)

        # Keep the button tip current even when the canvas resets the
        # settings itself — which happens after every completed rectangle.
        self.canvas.rectangle_settings_changed.connect(self._update_rectangle_tip)
        self.canvas.oval_settings_changed.connect(self._update_oval_tip)
        self.canvas.gradient_settings_changed.connect(self._update_gradient_tip)
        self.canvas.radial_settings_changed.connect(self._update_radial_tip)
        # The toolbar's live tool-settings readout follows every adjustable
        # setting change, whichever signal reports it.
        for changed in (
            self.canvas.tool_settings_changed,
            self.canvas.rectangle_settings_changed,
            self.canvas.oval_settings_changed,
            self.canvas.gradient_settings_changed,
            self.canvas.radial_settings_changed,
        ):
            changed.connect(self._update_tool_options)

        self.addToolBar(toolbar)
        self._mirror_actions[MirrorMode.NONE].setChecked(True)
        self.canvas.hover_changed.connect(self._on_hover_changed)

        act_next = QAction("Next Mirror Mode", self)
        act_next.setShortcut(QKeySequence(Qt.Key.Key_M))
        act_next.setStatusTip("Cycle to the next mirror painting mode")
        act_next.triggered.connect(lambda: self._cycle_mirror_mode(+1))
        self.addAction(act_next)

        act_prev = QAction("Previous Mirror Mode", self)
        act_prev.setShortcut(QKeySequence("Shift+M"))
        act_prev.setStatusTip("Cycle to the previous mirror painting mode")
        act_prev.triggered.connect(lambda: self._cycle_mirror_mode(-1))
        self.addAction(act_prev)

    def _cycle_mirror_mode(self, delta: int) -> None:
        """Activate the mirror mode ``delta`` steps away in the cycle."""
        modes = list(MIRROR_MODE_CYCLE)
        index = (modes.index(self.canvas.mirror_mode) + delta) % len(modes)
        self._mirror_actions[modes[index]].trigger()

    def _select_tool(self, tool: DrawTool) -> None:
        """Select the canvas drawing tool and gate its key controls.

        The erase area keys (``1`` … ``9``) and the shape toggle (Tab)
        are enabled only while the eraser is active; likewise the brush's
        size and shape keys only for the brush, the spray's size, density
        (``,`` / ``.``) and shape keys only for the spray tool, the blur's
        size and shape keys only for the blur tool, the
        rectangle's rounding keys (``0`` … ``9``), rotation (``,``, ``.``)
        and fill toggle (``F``) work only for the rectangle tool, and the
        oval's rotation and fill keys only for the oval tool, and the
        gradient's mode key only for the gradient tool, and the radial
        gradient's mode and rotation keys only for the radial tool, and
        the selection rotation (``,``, ``.``) for both select tools
        (rectangle and oval), and the wand's strength keys (``0`` … ``9``)
        only for the color select tool, and the color replace strength
        keys (``0`` … ``9``) only for the color replace tool. For every
        other tool they stay disabled and inert.
        """
        self.canvas.set_tool(tool)
        for action in self._erase_actions:
            action.setEnabled(tool == DrawTool.ERASER)
        self._update_erase_tip()
        for action in self._brush_actions:
            action.setEnabled(tool == DrawTool.BRUSH)
        self._update_brush_tip()
        for action in self._spray_actions:
            action.setEnabled(tool == DrawTool.SPRAY)
        self._update_spray_tip()
        for action in self._blur_actions:
            action.setEnabled(tool == DrawTool.BLUR)
        self._update_blur_tip()
        for action in self._rect_actions:
            action.setEnabled(tool == DrawTool.RECTANGLE)
        self._update_rectangle_tip()
        for action in self._oval_actions:
            action.setEnabled(tool == DrawTool.OVAL)
        self._update_oval_tip()
        for action in self._gradient_actions:
            action.setEnabled(tool == DrawTool.GRADIENT)
        self._update_gradient_tip()
        for action in self._radial_actions:
            action.setEnabled(tool == DrawTool.RADIAL_GRADIENT)
        self._update_radial_tip()
        for action in self._select_actions:
            action.setEnabled(tool in (DrawTool.RECT_SELECT, DrawTool.OVAL_SELECT))
        for action in self._wand_actions:
            action.setEnabled(tool == DrawTool.COLOR_SELECT)
        self._update_wand_tip()
        for action in self._replace_actions:
            action.setEnabled(tool == DrawTool.COLOR_REPLACE)
        self._update_replace_tip()
        # The picker adds a hex color to the hover readout; reserve its
        # width only while it is active and refresh the text right away.
        self._coord_label.setMinimumWidth(
            self._coord_base_width
            + (self._coord_hex_width if tool == DrawTool.COLOR_PICK else 0)
        )
        self._update_tool_options()
        self._on_hover_changed(self.canvas.hover_cell)

    def _set_erase_size(self, size: int) -> None:
        """Resize the erase area to ``size`` cells (keys 1 … 9)."""
        self.canvas.set_eraser_size(size)
        self._update_erase_tip()

    def _toggle_erase_shape(self) -> None:
        """Switch the erase area between square and circle (Tab)."""
        self.canvas.toggle_eraser_shape()
        self._update_erase_tip()

    def _update_erase_tip(self) -> None:
        """Reflect the current erase brush state in the eraser button tip."""
        shape = (
            "circle"
            if self.canvas.eraser_shape == EraserShape.CIRCLE
            else "square"
        )
        tip = (
            f"Erase pixels — {self.canvas.eraser_size} cell {shape}; "
            "keys 1…9 set the area size, Tab toggles square/circle"
        )
        action = self._tool_actions[DrawTool.ERASER]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _set_brush_size(self, size: int) -> None:
        """Resize the brush footprint to ``size`` cells (keys 1 … 9)."""
        self.canvas.set_brush_size(size)
        self._update_brush_tip()

    def _toggle_brush_shape(self) -> None:
        """Switch the brush footprint between square and circle (Tab)."""
        self.canvas.toggle_brush_shape()
        self._update_brush_tip()

    def _update_brush_tip(self) -> None:
        """Reflect the current brush state in its button tip."""
        shape = (
            "circle"
            if self.canvas.brush_shape == EraserShape.CIRCLE
            else "square"
        )
        tip = (
            f"Brush — {self.canvas.brush_size} cell {shape}; "
            "keys 1…9 set the area size, Tab toggles square/circle"
        )
        action = self._tool_actions[DrawTool.BRUSH]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _set_spray_size(self, size: int) -> None:
        """Resize the spray area to ``size`` cells (keys 1 … 9)."""
        self.canvas.set_spray_size(size)
        self._update_spray_tip()

    def _toggle_spray_shape(self) -> None:
        """Switch the spray area between square and circle (Tab)."""
        self.canvas.toggle_spray_shape()
        self._update_spray_tip()

    def _adjust_spray_density(self, delta: int) -> None:
        """Step the spray density by ``delta`` levels (``,`` / ``.`` keys)."""
        self.canvas.set_spray_density(self.canvas.spray_density + delta)
        self._update_spray_tip()

    def _update_spray_tip(self) -> None:
        """Reflect the current spray state in its button tip."""
        shape = (
            "circle"
            if self.canvas.spray_shape == EraserShape.CIRCLE
            else "square"
        )
        tip = (
            f"Spray — {self.canvas.spray_size} cell {shape}, density "
            f"{self.canvas.spray_density}; keys 1…9 set the area size, "
            ", and . the density, Tab toggles square/circle"
        )
        action = self._tool_actions[DrawTool.SPRAY]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _set_blur_size(self, size: int) -> None:
        """Resize the blur area to ``size`` cells (keys 1 … 9)."""
        self.canvas.set_blur_size(size)
        self._update_blur_tip()

    def _toggle_blur_shape(self) -> None:
        """Switch the blur area between square and circle (Tab)."""
        self.canvas.toggle_blur_shape()
        self._update_blur_tip()

    def _adjust_blur_strength(self, delta: int) -> None:
        """Step the blur strength by ``delta`` levels (``,`` / ``.`` keys)."""
        self.canvas.set_blur_strength(self.canvas.blur_strength + delta)
        self._update_blur_tip()

    def _update_blur_tip(self) -> None:
        """Reflect the current blur state in its button tip."""
        shape = (
            "circle"
            if self.canvas.blur_shape == EraserShape.CIRCLE
            else "square"
        )
        tip = (
            f"Blur — {self.canvas.blur_size} cell {shape}, strength "
            f"{self.canvas.blur_strength}; keys 1…9 set the area size, "
            ", and . the strength, Tab toggles square/circle"
        )
        action = self._tool_actions[DrawTool.BLUR]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _update_tool_options(self) -> None:
        """Show the active tool's current settings in the toolbar readout.

        Driven by the canvas' ``tool_settings_changed`` and shape-tool
        ``*_settings_changed`` signals (so also the automatic resets after
        a committed rectangle, oval or gradient) plus :meth:`_select_tool`;
        tools without adjustable state show just their name.
        """
        canvas = self.canvas
        tool = canvas.tool
        if tool == DrawTool.ERASER:
            shape = "circle" if canvas.eraser_shape == EraserShape.CIRCLE else "square"
            text = f"Eraser: size {canvas.eraser_size} · {shape}"
        elif tool == DrawTool.BRUSH:
            shape = "circle" if canvas.brush_shape == EraserShape.CIRCLE else "square"
            text = f"Brush: size {canvas.brush_size} · {shape}"
        elif tool == DrawTool.SPRAY:
            shape = "circle" if canvas.spray_shape == EraserShape.CIRCLE else "square"
            text = (
                f"Spray: size {canvas.spray_size} · {shape} · "
                f"density {canvas.spray_density}"
            )
        elif tool == DrawTool.BLUR:
            shape = "circle" if canvas.blur_shape == EraserShape.CIRCLE else "square"
            text = (
                f"Blur: size {canvas.blur_size} · {shape} · "
                f"strength {canvas.blur_strength}"
            )
        elif tool == DrawTool.RECTANGLE:
            rounding = canvas.rectangle_rounding
            mode = "filled" if canvas.rectangle_filled else "outline"
            text = (
                f"Rectangle: {'sharp' if rounding == 0 else f'round {rounding}'} · "
                f"{int(canvas.rectangle_angle)}° · {mode}"
            )
        elif tool == DrawTool.OVAL:
            mode = "filled" if canvas.oval_filled else "outline"
            text = f"Oval: {int(canvas.oval_angle)}° · {mode}"
        elif tool == DrawTool.GRADIENT:
            mode = "dithered" if canvas.gradient_patterned else "smooth"
            text = f"Gradient: {mode}"
        elif tool == DrawTool.RADIAL_GRADIENT:
            mode = "dithered" if canvas.radial_patterned else "smooth"
            text = f"Radial Gradient: {mode} · {int(canvas.radial_angle)}°"
        elif tool == DrawTool.COLOR_SELECT:
            text = f"Color Select: strength {canvas.wand_strength}"
        elif tool == DrawTool.COLOR_REPLACE:
            text = f"Color Replace: strength {canvas.replace_strength}"
        else:
            names = {tool_id: name for tool_id, name, _, _ in TOOLS}
            text = names[tool]
        self._tool_options_label.setText(text)

    def _set_rectangle_rounding(self, level: int) -> None:
        """Round the rectangle corners to ``level`` (keys ``0`` … ``9``)."""
        self.canvas.set_rectangle_rounding(level)

    def _rotate_rectangle(self, delta_deg: float) -> None:
        """Rotate the rectangle by ``delta_deg`` degrees (`,` / `.` keys)."""
        self.canvas.rotate_rectangle(delta_deg)

    def _toggle_rectangle_fill(self) -> None:
        """Switch the rectangle between filled and outline-only (key ``F``)."""
        self.canvas.toggle_rectangle_fill()

    def _update_rectangle_tip(self) -> None:
        """Reflect the current rectangle settings in its button tip.

        Driven by :attr:`CanvasWidget.rectangle_settings_changed`, so it
        also shows the automatic reset after a completed rectangle.
        """
        mode = "filled" if self.canvas.rectangle_filled else "outline"
        rounding = self.canvas.rectangle_rounding
        angle = int(self.canvas.rectangle_angle)
        tip = (
            f"Rectangle — {mode}, corner rounding {rounding}, rotation {angle}°; "
            "keys 0…9 set the rounding, , and . rotate ±15°, F toggles fill"
        )
        action = self._tool_actions[DrawTool.RECTANGLE]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _rotate_oval(self, delta_deg: float) -> None:
        """Rotate the oval by ``delta_deg`` degrees (`,` / `.` keys)."""
        self.canvas.rotate_oval(delta_deg)

    def _toggle_oval_fill(self) -> None:
        """Switch the oval between filled and outline-only (key ``F``)."""
        self.canvas.toggle_oval_fill()

    def _update_oval_tip(self) -> None:
        """Reflect the current oval settings in its button tip.

        Driven by :attr:`CanvasWidget.oval_settings_changed`, so it also
        shows the automatic reset after a completed oval.
        """
        mode = "filled" if self.canvas.oval_filled else "outline"
        angle = int(self.canvas.oval_angle)
        tip = (
            f"Oval — {mode}, rotation {angle}°; , and . rotate ±15°, "
            "F toggles fill, Shift draws a perfect circle"
        )
        action = self._tool_actions[DrawTool.OVAL]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _toggle_gradient_pattern(self) -> None:
        """Switch the gradient between smooth and dithered (key ``F``)."""
        self.canvas.toggle_gradient_pattern()

    def _update_gradient_tip(self) -> None:
        """Reflect the current gradient mode in its button tip.

        Driven by :attr:`CanvasWidget.gradient_settings_changed`, so it
        also shows the automatic reset after a completed gradient.
        """
        mode = "dithered" if self.canvas.gradient_patterned else "smooth"
        tip = (
            f"Gradient — {mode}; F toggles smooth/dithered, "
            "Shift snaps to 45° steps"
        )
        action = self._tool_actions[DrawTool.GRADIENT]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _toggle_radial_pattern(self) -> None:
        """Switch the radial gradient between smooth and dithered (key ``F``)."""
        self.canvas.toggle_radial_pattern()

    def _rotate_radial(self, delta_deg: float) -> None:
        """Rotate the radial gradient by ``delta_deg`` degrees (`,` / `.` keys)."""
        self.canvas.rotate_radial(delta_deg)

    def _update_radial_tip(self) -> None:
        """Reflect the current radial gradient settings in its button tip.

        Driven by :attr:`CanvasWidget.radial_settings_changed`, so it
        also shows the automatic reset after a completed radial gradient.
        """
        mode = "dithered" if self.canvas.radial_patterned else "smooth"
        angle = int(self.canvas.radial_angle)
        tip = (
            f"Radial Gradient — {mode}, rotation {angle}°; drag an oval, "
            "colors run from the center to its rim; , and . rotate ±15°, "
            "F toggles smooth/dithered, Shift draws a perfect circle"
        )
        action = self._tool_actions[DrawTool.RADIAL_GRADIENT]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _set_wand_strength(self, level: int) -> None:
        """Set the color select strength to ``level`` (keys ``0`` … ``9``)."""
        self.canvas.set_wand_strength(level)
        self._update_wand_tip()

    def _update_wand_tip(self) -> None:
        """Reflect the current wand strength in its button tip."""
        level = self.canvas.wand_strength
        if level == 0:
            detail = "exactly the clicked color only"
        else:
            detail = f"colors within strength {level} of the clicked one"
        tip = (
            f"Color Select — selecting {detail}; keys 0…9 set the "
            "strength, Shift adds and Alt subtracts from the selection"
        )
        action = self._tool_actions[DrawTool.COLOR_SELECT]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _set_replace_strength(self, level: int) -> None:
        """Set the color replace strength to ``level`` (keys ``0`` … ``9``)."""
        self.canvas.set_replace_strength(level)
        self._update_replace_tip()

    def _update_replace_tip(self) -> None:
        """Reflect the current color replace strength in its button tip."""
        level = self.canvas.replace_strength
        if level == 0:
            detail = "exactly the clicked color only"
        else:
            detail = f"colors within strength {level} of the clicked one"
        tip = (
            f"Color Replace — swapping {detail} on the active layer for "
            "the foreground color; keys 0…9 set the strength, right "
            "button uses the background"
        )
        action = self._tool_actions[DrawTool.COLOR_REPLACE]
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _on_hover_changed(self, cell: tuple[int, int] | None) -> None:
        """Show the hovered cell in the toolbar as 1-based ``col : row``.

        While the color picker is active the composited color under the
        cursor follows as ``#RRGGBB``, previewing exactly what a click
        would take into the palette.
        """
        if cell is None:
            self._coord_label.setText("")
            return
        text = f"{cell[0] + 1} : {cell[1] + 1}"
        if self.canvas.tool == DrawTool.COLOR_PICK:
            hex_color = self.canvas.view_color(cell).name(
                QColor.NameFormat.HexRgb
            )
            text += f" {hex_color.upper()}"
        self._coord_label.setText(text)

    def _on_color_picked(self, color: QColor, is_background: bool) -> None:
        """Route a picked color into the palette's background or foreground."""
        if is_background:
            self.palette.set_background_color(color)
        else:
            self.palette.set_foreground_color(color)

    def _on_new_file(self) -> None:
        """Ask for a resolution and show a blank drawing of that size."""
        dialog = NewImageDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        size = dialog.image_size()
        self.canvas.set_image_size(size.width(), size.height())
        self._file_path = None
        self._saved_fingerprint = None
        self._update_title()

    # --- save and load ------------------------------------------------------

    def _on_save_file(self) -> None:
        """Write the layer stack to a ``.ppaint`` file.

        The first save asks for a location; afterwards Ctrl+S keeps
        writing to the same file (like most simple editors).
        """
        if not self.canvas.layers.is_ready:
            QMessageBox.information(
                self,
                "Save Image",
                "There is nothing to save yet.\nUse File > New... to create an image.",
            )
            return

        path = self._file_path
        if path is None:
            suggested = os.path.join(os.path.expanduser("~"), f"untitled{fileformat.SUFFIX}")
            path, _ = QFileDialog.getSaveFileName(
                self, "Save Image", suggested, fileformat.FILE_FILTER
            )
            if not path:
                return  # dialog cancelled
            if not path.lower().endswith(fileformat.SUFFIX):
                path += fileformat.SUFFIX

        try:
            fileformat.save_image(self.canvas.layers, path)
        except OSError as error:
            QMessageBox.critical(
                self, "Save Image", f"Could not save the file:\n{error}"
            )
            return

        self._file_path = path
        self._saved_fingerprint = fileformat.content_fingerprint(
            self.canvas.layers
        )
        self._update_title()

    def _on_export_png(self) -> None:
        """Write the flattened image to a PNG file chosen by the user.

        The visible layers are merged first (hidden ones left out,
        transparency kept), then written as a plain PNG. Unlike saving,
        exporting never associates a file with the project: the current
        ``.ppaint`` path and saved state stay as they are, so the quit
        prompt is unaffected by an export.
        """
        if not self.canvas.layers.is_ready:
            QMessageBox.information(
                self,
                "Export PNG",
                "There is nothing to export yet.\nUse File > New... to create an image.",
            )
            return

        if self._file_path is not None:
            suggested = os.path.splitext(self._file_path)[0] + ".png"
        else:
            suggested = os.path.join(os.path.expanduser("~"), "untitled.png")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PNG", suggested, fileformat.EXPORT_FILTER
        )
        if not path:
            return  # dialog cancelled
        if not path.lower().endswith(".png"):
            path += ".png"

        try:
            fileformat.export_png(self.canvas.layers, path)
        except fileformat.FileFormatError as error:
            QMessageBox.critical(
                self, "Export PNG", f"Could not export the file:\n{error}"
            )

    def _on_open_file(self) -> None:
        """Replace the canvas content with a ``.ppaint`` project."""
        start_dir = (
            os.path.dirname(self._file_path) if self._file_path else os.path.expanduser("~")
        )
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Image", start_dir, fileformat.FILE_FILTER
        )
        if not path:
            return  # dialog cancelled

        try:
            project = fileformat.load_image(path)
        except fileformat.FileFormatError as error:
            QMessageBox.warning(self, "Open Image", str(error))
            return

        self.canvas.load_project(project)
        self._file_path = path
        self._saved_fingerprint = fileformat.content_fingerprint(
            self.canvas.layers
        )
        self._update_title()

    def _on_import_file(self) -> None:
        """Replace the canvas with a new project built from an image file.

        The picture lands on layer 1 of an otherwise empty stack sized to
        it (see :func:`pixelpaint.fileformat.import_image`). Unlike Open,
        the imported raster is not associated as the project file: the
        document stays untitled, so Ctrl+S asks for a name and the quit
        prompt treats it as unsaved work.
        """
        start_dir = (
            os.path.dirname(self._file_path) if self._file_path else os.path.expanduser("~")
        )
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Image", start_dir, fileformat.IMPORT_FILTER
        )
        if not path:
            return  # dialog cancelled

        try:
            project = fileformat.import_image(path)
        except fileformat.FileFormatError as error:
            QMessageBox.warning(self, "Import Image", str(error))
            return

        self.canvas.load_project(project)
        self._file_path = None
        self._saved_fingerprint = None
        self._update_title()

    def _update_title(self) -> None:
        """Show the project file name, or the image size while untitled."""
        if self._file_path is not None:
            self.setWindowTitle(
                f"PixelPaint - {os.path.basename(self._file_path)}"
            )
        elif self.canvas.layers.is_ready:
            layers = self.canvas.layers
            self.setWindowTitle(
                f"PixelPaint - {layers.width} x {layers.height}"
            )
        else:
            self.setWindowTitle("PixelPaint")
