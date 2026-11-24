"""The selectable drawing tools."""

from __future__ import annotations

import enum


class DrawTool(enum.IntEnum):
    """Tools that paint into the active layer on canvas clicks and drags.

    A tool never interferes with the mirror mode; both are selected
    independently in the toolbar.
    """

    #: Paint single cells: left button foreground, right button background.
    PENCIL = enum.auto()
    #: Paint a sized square/circular footprint with the pattern colors.
    BRUSH = enum.auto()
    #: Random-dot airbrush over a sized footprint; keys set size and density.
    SPRAY = enum.auto()
    #: Rubber-band straight line: drag to preview, release commits.
    LINE = enum.auto()
    #: Remove pixels in a resizable square/circular area around the cursor.
    ERASER = enum.auto()
    #: Soften existing pixels by averaging them with their neighborhood in a
    #: resizable square/circular area; drag like the eraser.
    BLUR = enum.auto()
    #: Rubber-band rectangle: drag to preview, release commits; keys shape it.
    RECTANGLE = enum.auto()
    #: Rubber-band oval: drag to preview, release commits; keys shape it.
    OVAL = enum.auto()
    #: Flood-fill the connected area of equal color under the cursor.
    FILL = enum.auto()
    #: Rubber-band whole-image gradient along the drag line.
    GRADIENT = enum.auto()
    #: Rubber-band oval filled with a radial ramp: foreground at the center,
    #: background at the rim; drag and keys like the oval tool.
    RADIAL_GRADIENT = enum.auto()
    #: Rubber-band rectangle selection: drag to preview, release commits;
    #: keys shape it. Selects cells instead of painting them.
    RECT_SELECT = enum.auto()
    #: Rubber-band oval selection like the oval tool's shape: drag corner
    #: to corner, ``,`` / ``.`` rotate, Shift a circle. Selects, paints none.
    OVAL_SELECT = enum.auto()
    #: Click-select the connected area of colors close to the clicked one;
    #: digit keys set the color tolerance. Selects cells, paints none.
    COLOR_SELECT = enum.auto()
    #: One-shot click that replaces every pixel of the clicked color (within
    #: a strength-set tolerance) on the active layer with fg/bg color.
    COLOR_REPLACE = enum.auto()
    #: Eyedropper: click copies the composited color under the cursor into
    #: the foreground (left button) or background (right button) color.
    COLOR_PICK = enum.auto()
    #: Drag to shift existing pixels by whole cells — the selected area,
    #: or the whole active layer without one; Shift constrains to an axis.
    MOVE = enum.auto()
    #: Drag to pan the view when zoomed in; paints nothing.
    HAND = enum.auto()


#: One ``(tool, name, shortcut, tooltip)`` entry per selectable tool, in
#: toolbar order. ``shortcut`` is empty for tools without a key binding;
#: the main window builds its icon buttons from this table (icons come
#: from :func:`pixelpaint.icons.make_tool_icon`, keyed by the tool).
TOOLS = (
    (
        DrawTool.PENCIL,
        "Pencil",
        "P",
        "Paint single pixels — left button foreground color, "
        "right button background color",
    ),
    (
        DrawTool.BRUSH,
        "Brush",
        "B",
        "Paint a sized square or circular area with the pattern colors — "
        "keys 1…9 set the size, Tab toggles square/circle",
    ),
    (
        DrawTool.SPRAY,
        "Spray",
        "A",
        "Random-dot airbrush over a sized area — keys 1…9 set the size, "
        ", and . the density, Tab toggles square/circle",
    ),
    (
        DrawTool.LINE,
        "Line",
        "L",
        "Straight line — drag to preview, release to commit; "
        "hold Shift to snap to 45° steps",
    ),
    (
        DrawTool.ERASER,
        "Eraser",
        "E",
        "Erase pixels — keys 1…9 set the area size, Tab toggles square/circle",
    ),
    (
        DrawTool.BLUR,
        "Blur",
        "U",
        "Smooth pixels by averaging their neighborhood — keys 1…9 set "
        "the area size, Tab toggles square/circle",
    ),
    (
        DrawTool.RECTANGLE,
        "Rectangle",
        "R",
        "Drag out a rectangle — keys 0…9 set the corner rounding, "
        ", and . rotate ±15°, F toggles fill/outline",
    ),
    (
        DrawTool.OVAL,
        "Oval",
        "O",
        "Drag out an oval — , and . rotate ±15°, F toggles fill/outline, "
        "hold Shift for a perfect circle",
    ),
    (
        DrawTool.FILL,
        "Fill",
        "G",
        "Flood-fill the area of equal color under the cursor with the "
        "selected pattern — click or drag across areas",
    ),
    (
        DrawTool.GRADIENT,
        "Gradient",
        "D",
        "Whole-image gradient from foreground to background along the "
        "drag — hold Shift for 45° steps, F toggles smooth/dithered",
    ),
    (
        DrawTool.RADIAL_GRADIENT,
        "Radial Gradient",
        "J",
        "Oval filled with a radial gradient — foreground at the center, "
        "background at the rim; , and . rotate ±15°, hold Shift for a "
        "perfect circle, F toggles smooth/dithered",
    ),
    (
        DrawTool.RECT_SELECT,
        "Select",
        "S",
        "Drag out a rectangle selection — , and . rotate ±15°, hold "
        "Shift for a square; painting stays inside the selection",
    ),
    (
        DrawTool.OVAL_SELECT,
        "Oval Select",
        "T",
        "Drag out an oval selection — , and . rotate ±15°, hold Shift "
        "for a circle; painting stays inside the selection",
    ),
    (
        DrawTool.COLOR_SELECT,
        "Color Select",
        "W",
        "Click to select the connected area of colors close to the "
        "clicked one — keys 0…9 set the strength, Shift adds and Alt "
        "subtracts from the selection",
    ),
    (
        DrawTool.COLOR_REPLACE,
        "Color Replace",
        "C",
        "Replace every pixel of the clicked color on the active layer "
        "with the foreground color — keys 0…9 set the strength, right "
        "button uses the background",
    ),
    (
        DrawTool.COLOR_PICK,
        "Color Picker",
        "I",
        "Copy the color under the cursor — left button to the foreground, "
        "right button to the background; samples what you see across all "
        "visible layers",
    ),
    (
        DrawTool.MOVE,
        "Move",
        "V",
        "Drag to move the selected area — or the whole active layer "
        "without one — in whole cells; hold Shift to constrain to "
        "horizontal/vertical",
    ),
    (
        DrawTool.HAND,
        "Hand",
        "H",
        "Drag to pan the view when zoomed in — paints nothing; a new or "
        "loaded image recenters it",
    ),
)
