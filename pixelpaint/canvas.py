"""The drawing canvas widget."""

from __future__ import annotations

import enum
import math
import random
from dataclasses import dataclass

from PySide6.QtCore import Qt, QPointF, QPoint, QRect, QSize, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import QWidget

from pixelpaint import fileformat
from pixelpaint.layers import LAYER_COUNT, LayerStack
from pixelpaint.patterns import Pattern, SOLID
from pixelpaint.tools import DrawTool

#: Blank space kept around the image (in screen pixels).
CANVAS_MARGIN = 16

#: Fill color of empty (transparent) canvas areas.
CANVAS_GRAY = QColor(128, 128, 128)

#: Color of the grid lines and the border around the drawing.
GRID_DARK = QColor(102, 102, 102)

#: Color of the grid: cell lines across the canvas and 1 px frames around
#: painted blocks, shown when the grid view is on (View > Show Grid).
GRID_LINE = QColor(0, 0, 0)

#: Only draw the grid when blocks are at least this wide (px).
MIN_GRID_BLOCK = 4

#: Number every LABEL_STEP-th column/row above and left of the image,
#: plus the first one, i.e. positions 1, 5, 10, 15 ...
LABEL_STEP = 5

#: Gap between an axis number and the image border (screen pixels).
LABEL_GAP = 3

#: Block size range selectable with the mouse wheel.
BLOCK_SIZE_MIN = 1
BLOCK_SIZE_MAX = 50

#: Colors of the Krita-style double outline around the hovered cell.
HOVER_OUTER = QColor(0, 0, 0)
HOVER_INNER = QColor(255, 255, 255)


class MirrorMode(enum.IntEnum):
    """Symmetry modes for painting; mirrors reflect at the image bounds.

    ``HORIZONTAL`` mirrors left ↔ right (reflection at the vertical
    center line), ``VERTICAL`` mirrors top ↔ bottom. ``DIAGONAL_45`` is
    mandala symmetry: both axes plus both diagonals, i.e. up to eight
    copies of every stroke. Reflections that would land outside a
    non-square image are skipped.
    """

    NONE = 0
    HORIZONTAL = enum.auto()
    VERTICAL = enum.auto()
    BOTH = enum.auto()
    DIAGONAL_45 = enum.auto()


#: Order in which the ``M`` shortcut cycles through the mirror modes.
MIRROR_MODE_CYCLE = (
    MirrorMode.NONE,
    MirrorMode.HORIZONTAL,
    MirrorMode.VERTICAL,
    MirrorMode.BOTH,
    MirrorMode.DIAGONAL_45,
)


class EraserShape(enum.IntEnum):
    """Footprint shape of the eraser, brush and spray tools' brush.

    Both shapes share one bounding box centered on the cursor cell:
    ``SQUARE`` uses the whole n×n block, ``CIRCLE`` only those cells
    whose center lies within radius n/2 of the brush center. For odd
    sizes that center is the middle cell itself; for even sizes it is
    the corner where the four middle cells meet. Size 1 always means
    exactly one pixel.
    """

    SQUARE = enum.auto()
    CIRCLE = enum.auto()


#: Footprint area size range selectable with the keys ``1`` … ``9`` —
#: shared by the eraser, brush, spray and blur tools.
FOOTPRINT_SIZE_MIN = 1
FOOTPRINT_SIZE_MAX = 9

#: Default blur area size in cells (keys ``1`` … ``9`` adjust it like the
#: other area tools'); size 1 would average every pixel with itself only,
#: so the tool starts one step larger to be immediately useful.
BLUR_SIZE_DEFAULT = 3

#: Blur strength levels set with ``,`` / ``.``; the smoothed result is
#: blended over the current pixels with ``(level / MAX) ** 2``, so the
#: default 3 softens very gently while level 9 applies the full gradient.
BLUR_STRENGTH_MIN = 1
BLUR_STRENGTH_MAX = 9
BLUR_STRENGTH_DEFAULT = 3

#: Per-cell weight decay of the blur's diamond kernel (per unit distance);
#: tuned so an isolated opaque pixel spreads into a smooth pyramid of about
#: alpha 35 → 20 → 10 → 5 per step at mid sizes.
BLUR_DECAY = 0.54

#: Spray density levels set with ``,`` / ``.``; a footprint cell paints at
#: each stroke step with probability ``density / SPRAY_DENSITY_SPAN``.
SPRAY_DENSITY_MIN = 1
SPRAY_DENSITY_MAX = 9
SPRAY_DENSITY_DEFAULT = 3
SPRAY_DENSITY_SPAN = 25

#: Screen pixels of the image that must stay on screen while panning.
HAND_MARGIN = 32

#: Color that erases a layer pixel: fully transparent.
TRANSPARENT = QColor(0, 0, 0, 0)

#: Highest corner rounding level of the rectangle tool (keys ``1`` … ``9``;
#: ``0`` keeps the corners sharp). One level is one image cell of radius.
RECT_ROUNDING_MAX = 9

#: Rotation step in degrees applied by the rectangle keys ``,`` and ``.``.
RECT_ROTATION_STEP = 15

#: Shape every new rectangle starts with: after one is committed the tool
#: resets to sharp corners, angle 0° and unfilled outline mode.
RECT_ROUNDING_DEFAULT = 0
RECT_ANGLE_DEFAULT = 0.0
RECT_FILLED_DEFAULT = False

#: Rotation step in degrees applied by the oval keys ``,`` and ``.``.
OVAL_ROTATION_STEP = 15

#: Shape every new oval starts with: after one is committed the tool
#: resets to angle 0° and unfilled outline mode.
OVAL_ANGLE_DEFAULT = 0.0
OVAL_FILLED_DEFAULT = False

#: Mode every new gradient starts with: after one is committed the tool
#: resets from dithered pattern mode back to smooth blending.
GRADIENT_PATTERNED_DEFAULT = False

#: Mode every new radial gradient starts with, same reset as the linear
#: gradient's: dithered pattern mode goes back to smooth blending.
RADIAL_PATTERNED_DEFAULT = False

#: Rotation step in degrees applied by the radial gradient keys ``,`` and ``.``.
RADIAL_ROTATION_STEP = 15

#: Angle every new radial gradient starts with: after one is committed the
#: tool resets to angle 0°, like the oval's.
RADIAL_ANGLE_DEFAULT = 0.0

#: Rotation step in degrees applied by the selection keys ``,`` and ``.``.
SELECT_ROTATION_STEP = 15

#: Angle every new rectangle selection starts with: after one is committed
#: the tool resets to 0°.
SELECT_ANGLE_DEFAULT = 0.0

#: Color tolerance levels of the color select (wand) tool, set with keys
#: ``0`` … ``9``; level 0 selects only cells of exactly the clicked color.
WAND_STRENGTH_MIN = 0
WAND_STRENGTH_MAX = 9
WAND_STRENGTH_DEFAULT = 3

#: Strength levels of the color replace tool, set with keys ``0`` … ``9`` —
#: its own independent level on the very same :func:`_color_tolerance` scale
#: as the wand's.
REPLACE_STRENGTH_MIN = 0
REPLACE_STRENGTH_MAX = 9
REPLACE_STRENGTH_DEFAULT = 3

#: Per-channel color distance accepted at maximum strength. Deliberately
#: far below the full 255 span — one eighth of it, so every level widens
#: by 8 — because even level 9 should only take in shaded variants of the
#: clicked color and never jump to plainly different ones (or across the
#: transparency boundary).
WAND_TOLERANCE_MAX = 72

#: Translucent tints of the wand's live hover preview: light for a click
#: that replaces or adds to the selection, reddish while Alt signals a
#: subtracting one.
WAND_PREVIEW_ADD = QColor(255, 255, 255, 70)
WAND_PREVIEW_SUBTRACT = QColor(255, 60, 60, 70)

#: Alternating colors of the stipple border ("marching ants" without an
#: animation timer) marking the selected area on the canvas. The cell's
#: parity picks the color, so the border stays visible over dark and light
#: content alike at any zoom.
SELECTION_ANT_DARK = QColor(0, 0, 0)
SELECTION_ANT_LIGHT = QColor(255, 255, 255)

#: Opacity of the live paste preview painted while positioning clipboard
#: content (so the image underneath stays recognizable).
PASTE_PREVIEW_ALPHA = 190

#: Standard 4×4 Bayer matrix for ordered dithering, normalized by 16 in
#: :func:`_bayer_threshold`. The cell keeps foreground while its gradient
#: value stays under the threshold, so the dot density follows the ramp.
_BAYER_4X4 = (
    (0, 8, 2, 10),
    (12, 4, 14, 6),
    (3, 11, 1, 9),
    (15, 7, 13, 5),
)


def _bayer_threshold(col: int, row: int) -> float:
    """The normalized Bayer dither threshold (0 … 1) of cell ``(col, row)``."""
    return (_BAYER_4X4[row % 4][col % 4] + 0.5) / 16.0


def _grid_pen() -> QPen:
    """Hairline pen for the grid: exactly one *device* pixel wide.

    A cosmetic pen keeps its one-pixel width independent of the display's
    device pixel ratio, so the grid never thickens on HiDPI screens.
    """
    pen = QPen(GRID_LINE)
    pen.setWidth(1)
    pen.setCosmetic(True)
    return pen


def _line_cells(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    """All cells on the 8-connected Bresenham line from ``start`` to
    ``end``, both endpoints included (just ``[start]`` when they are equal).
    """
    x0, y0 = start
    x1, y1 = end
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    cells: list[tuple[int, int]] = []
    while True:
        cells.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return cells
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def _color_distance(a: QColor, b: QColor) -> int:
    """The per-channel maximum difference of two colors (0 … 255).

    Chebyshev distance over all four RGBA channels: identical colors
    measure 0, so a tolerance of 0 accepts exactly the cells a plain
    equality test would. Alpha counts like any other channel, which keeps
    painted pixels from matching empty (transparent) canvas below a high
    tolerance.
    """
    return max(
        abs(a.red() - b.red()),
        abs(a.green() - b.green()),
        abs(a.blue() - b.blue()),
        abs(a.alpha() - b.alpha()),
    )


def _color_tolerance(level: int) -> int:
    """The per-channel color distance a strength level allows.

    Shared by the wand's and color replace tool's ``0`` … ``9`` keys.
    Level 0 means exact match; every further step adds one ninth of
    :data:`WAND_TOLERANCE_MAX`, i.e. 8 units — enough for shaded variants
    at the top level, too little to reach a different color or empty
    canvas.
    """
    return round(level * WAND_TOLERANCE_MAX / WAND_STRENGTH_MAX)


def _flood_fill_cells(
    width: int,
    height: int,
    start: tuple[int, int],
    color_at,
    tolerance: int = 0,
) -> list[tuple[int, int]]:
    """All cells of the 4-connected region sharing ``start``'s color.

    The region grows from ``start`` over up/down/left/right neighbours only
    — never diagonally, so a fill cannot leak through an X-shaped corner in
    a boundary — while ``color_at(cell)`` returns the cell's current color
    and equality picks the cells to include (transparency is just another
    color). With ``tolerance`` > 0 a neighbor joins as soon as its distance
    from ``start``'s color (:func:`_color_distance`, measured against the
    fixed clicked color so regions never creep along gradients) is at most
    that value; the default 0 reproduces exact matching. Bounds keep the
    walk inside the image; ``start`` itself is always part of the result.
    """
    target = color_at(start)
    cells = [start]
    seen = {start}
    while cells:
        col, row = cells.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cell = (col + dx, row + dy)
            if (
                cell not in seen
                and 0 <= cell[0] < width
                and 0 <= cell[1] < height
                and _color_distance(color_at(cell), target) <= tolerance
            ):
                seen.add(cell)
                cells.append(cell)
    return seen


def _snap_line_endpoint(
    start: tuple[int, int], end: tuple[int, int]
) -> tuple[int, int]:
    """Snap ``end`` to the nearest of the 8 main line directions.

    Used for Shift-constrained lines: horizontal, vertical or one of the
    two 45° diagonals, keeping the (snapped) distance along the dominant
    axis.
    """
    dx, dy = end[0] - start[0], end[1] - start[1]
    ax, ay = abs(dx), abs(dy)
    if ay * 2 <= ax:  # closest to horizontal (also covers equal zero)
        return (start[0] + dx, start[1])
    if ax * 2 <= ay:  # closest to vertical
        return (start[0], start[1] + dy)
    length = max(ax, ay)  # diagonal: give both legs the longer extent
    sx = 1 if dx > 0 else -1
    sy = 1 if dy > 0 else -1
    return (start[0] + sx * length, start[1] + sy * length)


def _snap_circle_endpoint(
    start: tuple[int, int], end: tuple[int, int]
) -> tuple[int, int]:
    """Snap ``end`` so the oval's bounding box becomes a square.

    Used for Shift-constrained ovals: both extents get the longer one,
    keeping the drag direction's signs (a zero leg keeps its side), so the
    resulting perfect circle always reaches under the pointer.
    """
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = max(abs(dx), abs(dy))
    sx = -1 if dx < 0 else 1
    sy = -1 if dy < 0 else 1
    return (start[0] + sx * length, start[1] + sy * length)


_BLUR_KERNELS: dict[tuple[int, object], tuple[tuple[int, int, float], ...]] = {}


def _blur_kernel(radius: int, shape: EraserShape) -> tuple[tuple[int, int, float], ...]:
    """The blur's smoothing kernel: exponentially decaying weights.

    Each tap within ``radius`` carries weight ``BLUR_DECAY ** distance``,
    divided by the total — so solid areas come out exactly unchanged while
    an isolated pixel spreads into a smooth pyramid (roughly alpha
    35 → 20 → 10 → 5 per step at radius 3). The square shape measures
    distance along the axes (a diamond), the circle one straight-line;
    either way the row through the center decays identically. Cached per
    (radius, shape) because every stroke event re-reads it.
    """
    key = (radius, shape)
    taps = _BLUR_KERNELS.get(key)
    if taps is None:
        raw: dict[tuple[int, int], float] = {}
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                distance = (
                    math.hypot(dx, dy)
                    if shape == EraserShape.CIRCLE
                    else abs(dx) + abs(dy)
                )
                if distance <= radius:
                    raw[(dx, dy)] = BLUR_DECAY**distance
        total = sum(raw.values())
        taps = tuple(
            (dx, dy, weight / total) for (dx, dy), weight in sorted(raw.items())
        )
        _BLUR_KERNELS[key] = taps
    return taps


def _rim(cells: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The subset of ``cells`` tracing a continuous one-cell-wide outline.

    Keeps every cell with at least one 4-neighbour outside the set, so the
    border is exactly one cell thick and never spreads beyond the filled
    silhouette — at any rotation angle.
    """
    inside = set(cells)
    return [
        cell
        for cell in cells
        if not all(
            (cell[0] + dx, cell[1] + dy) in inside
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        )
    ]


#: Sub-points sampled across a cell edge when deciding rotated rounded
#: corners by area coverage (a ``k``-by-``k`` grid per cell).
_RECT_COVERAGE_SAMPLES = 4


def _rect_frame_contains(
    c: int, r: int, width: int, height: int, level: int
) -> bool:
    """Whether cell ``(c, r)`` of a ``width``-by-``height`` rectangle frame
    lies inside its corners rounded by an arc of radius ``level`` cells.

    Near each corner the shape boundary is a quarter circle tangent to both
    edges at distance ``level``; a cell within that zone whose outer corner
    vertex — at whole-cell distances ``i`` and ``j`` from the frame corner —
    falls outside the circle is cut away. The result is a true round taper:
    level 1 removes exactly one corner cell, every higher level follows the
    growing arc with strictly more cells. Used for sharp and axis-aligned
    rectangles; rotated ones measure area coverage against the very same
    outline instead (see :func:`_rectangle_cells`). ``level`` must be
    pre-clamped to at most half the shorter side (0 keeps sharp corners).
    """
    if not 0 <= c < width or not 0 <= r < height:
        return False
    if not level:
        return True
    i = min(c, width - 1 - c)
    j = min(r, height - 1 - r)
    if i >= level or j >= level:
        return True  # outside the corner's zone
    return (level - i) ** 2 + (level - j) ** 2 <= level * level


def _rectangle_cells(
    start: tuple[int, int],
    end: tuple[int, int],
    rounding: int,
    angle_deg: float,
    filled: bool,
) -> list[tuple[int, int]]:
    """All cells covered by the rectangle from corner ``start`` to corner
    ``end``, both inclusive.

    The cell rectangle between the corners is rotated around its center by
    ``angle_deg`` (positive turns counterclockwise on screen) with its
    corners rounded by ``rounding`` cells (clamped to half the shorter
    side). Sharp and axis-aligned rectangles keep the exact vertex test: a
    cell belongs to the shape when its own frame cell survives the corner
    cut (see :func:`_rect_frame_contains`). A rotated rounded rectangle
    instead measures how much of every cell lies inside that very same
    outline — sampling one point per cell would make the corner arcs crawl
    with spikes and gaps, because cells near an arc snap in and out with
    tiny shifts of the test point. Here each cell's center decides directly
    when it is clearly inside or outside, and only boundary cells are probed
    on a :data:`_RECT_COVERAGE_SAMPLES`-by-:data:`_RECT_COVERAGE_SAMPLES`
    grid; they belong to the shape when at least half of the probes fall
    within. The corner arcs quantize into smooth staircase lines this way,
    while straight edges stay where the center test puts them (up to cells
    the boundary crosses exactly in half). An unfilled
    rectangle keeps only its border: exactly those shape cells with at
    least one of their four neighbors outside the shape. This rim is always
    a continuous closed loop of one cell width — at every rotation angle —
    and never reaches beyond the filled silhouette. The result is not
    clipped to the image bounds.
    """
    x0 = min(start[0], end[0])
    y0 = min(start[1], end[1])
    w = abs(end[0] - start[0]) + 1
    h = abs(end[1] - start[1]) + 1
    level = min(rounding, min(w, h) // 2)
    cx, cy = x0 + w / 2, y0 + h / 2

    angle = math.radians(angle_deg % 360.0)
    cos_a, sin_a = math.cos(angle), math.sin(angle)

    # Half extents of the rotated rectangle's bounding box; the loops below
    # visit every cell whose center can possibly fall inside it. (A cell
    # covered by at least half reaches into the box with its center too.)
    half_w, half_h = w / 2, h / 2
    reach_x = abs(half_w * cos_a) + abs(half_h * sin_a)
    reach_y = abs(half_w * sin_a) + abs(half_h * cos_a)

    col_range = range(
        math.floor(cx - reach_x - 0.5), math.ceil(cx + reach_x - 0.5) + 1
    )
    row_range = range(
        math.floor(cy - reach_y - 0.5), math.ceil(cy + reach_y - 0.5) + 1
    )

    cells: list[tuple[int, int]] = []
    if not level or not angle_deg % 90.0:
        for col in col_range:
            for row in row_range:
                dx, dy = col + 0.5 - cx, row + 0.5 - cy
                # Inverse rotation into the rectangle's own frame (with
                # screen y pointing down, a counterclockwise turn maps
                # (x, y) to (x·cos + y·sin, −x·sin + y·cos), so its
                # transpose un-rotates).
                local_x = cos_a * dx - sin_a * dy
                local_y = sin_a * dx + cos_a * dy
                c = math.floor(local_x + half_w)  # cell coords in the frame
                r = math.floor(local_y + half_h)
                if _rect_frame_contains(c, r, w, h, level):
                    cells.append((col, row))
    else:
        radius = float(level)

        def sdf(x: float, y: float) -> float:
            # Signed distance to the rounded outline centered at the origin:
            # negative inside, 0 on the edge. The corner arcs have radius
            # ``radius`` and are tangent to the edges — the same boundary
            # the vertex test above follows at whole right angles.
            qx = abs(x) - (half_w - radius)
            qy = abs(y) - (half_h - radius)
            return (
                math.hypot(max(qx, 0.0), max(qy, 0.0))
                + min(max(qx, qy), 0.0)
                - radius
            )

        # Probe offsets of one cell, rotated into the shape's frame once so
        # boundary cells only need two additions per probe.
        step = 1.0 / _RECT_COVERAGE_SAMPLES
        probes = [
            (
                cos_a * ox - sin_a * oy,
                sin_a * ox + cos_a * oy,
            )
            for ox in (
                (o + 0.5) * step - 0.5 for o in range(_RECT_COVERAGE_SAMPLES)
            )
            for oy in (
                (o + 0.5) * step - 0.5 for o in range(_RECT_COVERAGE_SAMPLES)
            )
        ]
        # Every point of a cell lies within half its diagonal (√2 / 2) of
        # the center, so that margin decides whole cells without probing.
        half_diagonal = math.sqrt(2.0) / 2
        needed = _RECT_COVERAGE_SAMPLES * _RECT_COVERAGE_SAMPLES // 2
        for col in col_range:
            for row in row_range:
                dx, dy = col + 0.5 - cx, row + 0.5 - cy
                local_x = cos_a * dx - sin_a * dy
                local_y = sin_a * dx + cos_a * dy
                depth = sdf(local_x, local_y)
                if depth <= -half_diagonal:
                    cells.append((col, row))  # entirely inside
                    continue
                if depth >= half_diagonal:
                    continue  # entirely outside
                hit = sum(
                    1
                    for ox, oy in probes
                    if sdf(local_x + ox, local_y + oy) <= 0.0
                )
                if hit >= needed:
                    cells.append((col, row))

    if filled:
        return cells
    return _rim(cells)


def _ellipse_cells(
    start: tuple[int, int],
    end: tuple[int, int],
    angle_deg: float,
    filled: bool,
) -> list[tuple[int, int]]:
    """All cells covered by the oval from corner ``start`` to corner ``end``,
    both inclusive.

    The ellipse touches the corners' bounding box at its widest and tallest
    points; a cell counts as covered when its center lies inside it — the
    same nearest-cell sampling the sharp rectangle uses. ``angle_deg`` turns
    the shape around its center, positive counterclockwise on screen.
    ``filled`` returns the full silhouette, otherwise its continuous
    one-cell-wide rim (see :func:`_rim`). Degenerate drags stay sensible: a
    single click yields just that cell, a thin extent a lens-like sliver.
    """
    x0 = min(start[0], end[0])
    y0 = min(start[1], end[1])
    w = abs(end[0] - start[0]) + 1
    h = abs(end[1] - start[1]) + 1
    cx, cy = x0 + w / 2, y0 + h / 2

    angle = math.radians(angle_deg % 360.0)
    cos_a, sin_a = math.cos(angle), math.sin(angle)

    # Half extents of the rotated ellipse's bounding box; the loops below
    # visit every cell whose center can possibly fall inside it. (A cell
    # covered by at least half reaches into the box with its center too.)
    half_w, half_h = w / 2, h / 2
    reach_x = abs(half_w * cos_a) + abs(half_h * sin_a)
    reach_y = abs(half_w * sin_a) + abs(half_h * cos_a)

    col_range = range(
        math.floor(cx - reach_x - 0.5), math.ceil(cx + reach_x - 0.5) + 1
    )
    row_range = range(
        math.floor(cy - reach_y - 0.5), math.ceil(cy + reach_y - 0.5) + 1
    )

    cells: list[tuple[int, int]] = []
    for col in col_range:
        for row in row_range:
            dx, dy = col + 0.5 - cx, row + 0.5 - cy
            # Inverse rotation into the ellipse's own frame (with screen y
            # pointing down, a counterclockwise turn maps (x, y) to
            # (x·cos + y·sin, −x·sin + y·cos), so its transpose un-rotates).
            local_x = cos_a * dx - sin_a * dy
            local_y = sin_a * dx + cos_a * dy
            if (local_x / half_w) ** 2 + (local_y / half_h) ** 2 <= 1.0:
                cells.append((col, row))

    if filled:
        return cells
    return _rim(cells)


def _gradient_cells(
    width: int,
    height: int,
    start: tuple[int, int],
    end: tuple[int, int],
) -> list[tuple[tuple[int, int], float]]:
    """Every cell of a ``width``-by-``height`` image with its gradient value.

    The drag from ``start`` to ``end`` (cell centers) defines the ramp axis;
    each cell's value is the projection of its center onto that axis,
    normalized so ``0`` sits at ``start`` and ``1`` at ``end``, clamped for
    cells beyond the endpoints. A zero-length drag has no direction, so it
    yields no cells.
    """
    vx, vy = end[0] - start[0], end[1] - start[1]
    length_sq = vx * vx + vy * vy
    if not length_sq:
        return []
    sx, sy = start[0] + 0.5, start[1] + 0.5
    cells: list[tuple[tuple[int, int], float]] = []
    for row in range(height):
        for col in range(width):
            t = ((col + 0.5 - sx) * vx + (row + 0.5 - sy) * vy) / length_sq
            cells.append(((col, row), min(1.0, max(0.0, t))))
    return cells


def _radial_gradient_cells(
    start: tuple[int, int], end: tuple[int, int], angle_deg: float
) -> list[tuple[tuple[int, int], float]]:
    """Cells covered by the ellipse from corner ``start`` to corner ``end``,
    each with its radial ramp value.

    Coverage follows :func:`_ellipse_cells` at the given rotation — only
    cells whose center lies inside the (possibly turned) ellipse are
    painted, mirroring the oval tool's shape. Each covered cell's value is
    its normalized distance from the ellipse center measured in the
    ellipse's own frame: ``0`` at the center, ``1`` at the rim (a cell's
    center reaching the boundary exactly counts), so boundary and iso-color
    contours turn together with ``angle_deg`` (positive counterclockwise on
    screen; a tilted ellipse reaches beyond its drag corners). The result
    is not clipped to the image bounds; a single click yields just that
    cell with value ``0``.
    """
    x0 = min(start[0], end[0])
    y0 = min(start[1], end[1])
    w = abs(end[0] - start[0]) + 1
    h = abs(end[1] - start[1]) + 1
    cx, cy = x0 + w / 2, y0 + h / 2
    half_w, half_h = w / 2, h / 2

    angle = math.radians(angle_deg % 360.0)
    cos_a, sin_a = math.cos(angle), math.sin(angle)

    # Half extents of the rotated ellipse's bounding box (as in
    # _ellipse_cells): a turned ellipse reaches beyond its drag corners.
    reach_x = abs(half_w * cos_a) + abs(half_h * sin_a)
    reach_y = abs(half_w * sin_a) + abs(half_h * cos_a)

    cells: list[tuple[tuple[int, int], float]] = []
    for col in range(
        math.floor(cx - reach_x - 0.5), math.ceil(cx + reach_x - 0.5) + 1
    ):
        for row in range(
            math.floor(cy - reach_y - 0.5), math.ceil(cy + reach_y - 0.5) + 1
        ):
            dx, dy = col + 0.5 - cx, row + 0.5 - cy
            # Inverse rotation into the ellipse's own frame (same mapping
            # as _ellipse_cells: with screen y down, counterclockwise
            # un-rotates through this transpose).
            local_x = cos_a * dx - sin_a * dy
            local_y = sin_a * dx + cos_a * dy
            distance = math.sqrt((local_x / half_w) ** 2 + (local_y / half_h) ** 2)
            if distance <= 1.0:
                cells.append(((col, row), distance))
    return cells


@dataclass(frozen=True)
class _ClipboardContent:
    """Copied selection pixels, ready for a positioned paste.

    ``image`` is a crop of the source layer covering the selection's
    bounding box — ``bbox`` in image coordinates — and ``cells`` holds the
    selected cells as offsets into that crop. Keeping the mask (not just
    the rectangle) preserves rotated and inverted selections: pasting
    writes exactly the cells that were copied, wherever within the crop.
    """

    bbox: QRect
    image: QImage
    #: Selected cells as ``(col, row)`` offsets relative to ``bbox``'s top-left.
    cells: frozenset[tuple[int, int]]


class CanvasWidget(QWidget):
    """Displays a layered pixel image, magnified by an integer block size.

    Every image pixel is rendered as an ``x``-by-``x`` block of screen
    pixels. Initially the block size ``x`` is calculated so that the
    complete drawing fits into the available window space; it is then
    kept while the window is resized. Scrolling the mouse wheel over the
    canvas switches to a manual block size between
    :data:`BLOCK_SIZE_MIN` and :data:`BLOCK_SIZE_MAX`.

    All painting goes into the active layer of the :class:`LayerStack`
    exposed as :attr:`layers`, using the selected drawing tool
    (:attr:`tool`). The pencil paints with the foreground color on the
    left mouse button, the background color on the right button. The
    erase tool clears an area around the cursor — a square or circular
    footprint of :attr:`brush_size` cells (:attr:`eraser_shape`) — to
    full transparency; both mouse buttons act alike.

    While the pointer hovers over the image, the cell under it is marked
    with a double outline (black outside, white inside). With an active
    mirror mode (:meth:`set_mirror_mode`), every stroke paints all
    mirrored cells at once and the outline appears on each of them.

    The rectangle and oval selection tools (:attr:`DrawTool.RECT_SELECT`,
    :attr:`DrawTool.OVAL_SELECT`) drag out a selected area instead of
    painting one; see :attr:`LayerStack.selection` for its effect — while
    cells are selected, every painting tool applies inside that area only.
    The color select tool
    (:attr:`DrawTool.COLOR_SELECT`) instead grows the selection around the
    clicked cell over all connected cells whose colors stay within
    :attr:`wand_strength`'s tolerance of the clicked one; Shift and Alt add
    to or subtract from the current selection. Cut, copy and an
    interactively placed paste (:meth:`cut_selection`,
    :meth:`paste_clipboard`) move selections around, and
    :meth:`invert_selection` swaps selected and unselected cells.

    The move tool (:attr:`DrawTool.MOVE`) drags existing pixels instead of
    painting new ones: pressing grabs the selected cells of the active
    layer — or all its painted pixels when nothing is selected — dragging
    shifts them by whole cells (Shift constrains to one axis) behind a
    live preview, and releasing commits the shift as one undo step.
    """

    #: Emitted whenever the hovered cell changes, with a ``(col, row)``
    #: tuple (0-based) or ``None`` when the pointer left the image.
    hover_changed = Signal(object)

    #: Emitted whenever the rectangle tool's settings change — by key or by
    #: the automatic reset after a completed rectangle — so the toolbar can
    #: keep its tooltip in sync.
    rectangle_settings_changed = Signal()

    #: Emitted whenever the oval tool's settings change — by key or by the
    #: automatic reset after a completed oval — so the toolbar can keep its
    #: tooltip in sync.
    oval_settings_changed = Signal()

    #: Emitted whenever the gradient tool's mode changes — by key or by the
    #: automatic reset after a completed gradient — so the toolbar can keep
    #: its tooltip in sync.
    gradient_settings_changed = Signal()

    #: Emitted whenever the radial gradient tool's mode changes — by key or
    #: by the automatic reset after a completed radial gradient — so the
    #: toolbar can keep its tooltip in sync.
    radial_settings_changed = Signal()

    #: Emitted whenever any other tool's adjustable setting changes (area
    #: size/shape, spray density, blur strength, wand or replace strength),
    #: so the main window keeps its live settings readout current. The four
    #: shape tools report through their own ``*_settings_changed`` signals.
    tool_settings_changed = Signal()

    #: Emitted when the color picker samples a cell: the composited color
    #: under the cursor and whether the right button asked for it as the
    #: background color (the left one takes it as the foreground). The
    #: canvas itself never touches the palette — the main window routes
    #: this to :class:`ColorPaletteWidget`.
    color_picked = Signal(QColor, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        #: The painting layers shown on the canvas and edited by the panel.
        self._layers = LayerStack(self)
        self._block_size = 1
        self._auto_fit = True
        #: Panning shift (screen pixels) added to the centered image rect by
        #: the hand tool; a new or loaded image resets it.
        self._view_offset = QPoint(0, 0)
        #: Widget position and offset where a running hand drag started.
        self._pan_anchor: QPoint | None = None
        self._pan_start_offset = QPoint(0, 0)
        self._hover_cell: tuple[int, int] | None = None
        self._wheel_accum = 0
        self._paint_button: Qt.MouseButton | None = None
        self._painted_cell: tuple[int, int] | None = None
        self._stroke_mirror_mode = MirrorMode.NONE
        self._tool = DrawTool.PENCIL
        self._stroke_tool = DrawTool.PENCIL
        self._pattern = SOLID
        self._keep_background = False
        self._stroke_pattern = SOLID
        self._stroke_keep_background = False
        self._erase_size = FOOTPRINT_SIZE_MIN
        self._eraser_shape = EraserShape.SQUARE
        self._stroke_erase_size = FOOTPRINT_SIZE_MIN
        self._stroke_eraser_shape = EraserShape.SQUARE
        #: Brush tool footprint — its own size and shape, deliberately
        #: independent of the eraser's so switching tools never changes
        #: either one (adjusted by keys while the brush is selected).
        self._brush_size = FOOTPRINT_SIZE_MIN
        self._brush_shape = EraserShape.SQUARE
        self._stroke_brush_size = FOOTPRINT_SIZE_MIN
        self._stroke_brush_shape = EraserShape.SQUARE
        #: Spray tool footprint and dot density (same key pattern as the
        #: brush's, plus `,` / `.` for the density level).
        self._spray_size = FOOTPRINT_SIZE_MIN
        self._spray_shape = EraserShape.SQUARE
        self._spray_density = SPRAY_DENSITY_DEFAULT
        self._stroke_spray_size = FOOTPRINT_SIZE_MIN
        self._stroke_spray_shape = EraserShape.SQUARE
        self._stroke_spray_density = SPRAY_DENSITY_DEFAULT
        #: Blur tool footprint — its own size and shape, deliberately
        #: independent of the other area tools' settings; every application
        #: averages each cell's neighborhood (see :meth:`_paint_cell_blur`).
        self._blur_size = BLUR_SIZE_DEFAULT
        self._blur_shape = EraserShape.SQUARE
        self._blur_strength = BLUR_STRENGTH_DEFAULT
        self._stroke_blur_size = BLUR_SIZE_DEFAULT
        self._stroke_blur_shape = EraserShape.SQUARE
        self._stroke_blur_strength = BLUR_STRENGTH_DEFAULT
        #: Rubber-band shape preview state for line/rectangle/oval drags
        #: (valid only while dragging).
        self._shape_start: tuple[int, int] | None = None
        self._shape_raw_end: tuple[int, int] | None = None
        self._shape_shift = False
        #: Rectangle tool shape settings (adjusted by keys while it is
        #: selected, reset to the defaults after every completed rectangle).
        self._rect_rounding = RECT_ROUNDING_DEFAULT
        self._rect_angle = RECT_ANGLE_DEFAULT
        self._rect_filled = RECT_FILLED_DEFAULT
        #: Oval tool shape settings (adjusted by keys while it is selected,
        #: reset to the defaults after every completed oval).
        self._oval_angle = OVAL_ANGLE_DEFAULT
        self._oval_filled = OVAL_FILLED_DEFAULT
        #: Gradient tool mode (toggled by the key ``F`` while it is
        #: selected, reset to smooth blending after every gradient).
        self._gradient_patterned = GRADIENT_PATTERNED_DEFAULT
        #: Radial gradient tool mode (its own ``F`` toggle, independent of
        #: the linear gradient's; reset to smooth after every radial one).
        self._radial_patterned = RADIAL_PATTERNED_DEFAULT
        #: Radial gradient rotation in degrees (adjusted by ``,`` / ``.``
        #: while it is selected, reset to 0° after every completed one).
        self._radial_angle = RADIAL_ANGLE_DEFAULT
        #: Rubber-band selection preview state for rectangle-selection
        #: drags (valid only while dragging; painting machinery and undo
        #: are deliberately not involved — a selection changes no pixels).
        self._sel_start: tuple[int, int] | None = None
        self._sel_raw_end: tuple[int, int] | None = None
        self._sel_shift = False
        self._sel_angle = SELECT_ANGLE_DEFAULT
        #: Which select tool started the running drag (rectangle or oval);
        #: like the painting stroke's tool it keeps the shape stable even
        #: if another tool is chosen mid-drag.
        self._sel_tool = DrawTool.RECT_SELECT
        #: Color select (wand) tool strength (adjusted by keys ``0`` … ``9``
        #: while it is selected; unlike the shape tools it persists).
        self._wand_strength = WAND_STRENGTH_DEFAULT
        #: Color replace tool strength — its own level on the same scale,
        #: adjusted by keys ``0`` … ``9`` while that tool is selected.
        self._replace_strength = REPLACE_STRENGTH_DEFAULT
        #: The area the next wand click would select, shown as a live tint
        #: while hovering; recomputed on hover-cell, strength and content
        #: changes (valid only with the wand tool active over the image).
        self._wand_preview: frozenset[tuple[int, int]] | None = None
        #: Whether the running Alt key makes the wand preview signal a
        #: subtracting click (tracked from the mouse event modifiers).
        self._wand_preview_subtract = False
        #: Copied selection (see :class:`_ClipboardContent`), kept across
        #: documents until the next copy; and whether a positioned paste is
        #: waiting for its click.
        self._clipboard: _ClipboardContent | None = None
        self._paste_active = False
        #: Move tool drag state — while a drag runs, the grabbed cells of
        #: the active layer (``(col, row)`` → color), the widget position
        #: where its button went down, the current whole-cell offset and
        #: the preview image compositing the result (see
        #: :meth:`_move_preview_layer`). All ``None``/zero between drags.
        self._move_press_pos: QPoint | None = None
        self._move_shift = False
        self._move_offset: tuple[int, int] = (0, 0)
        self._move_snapshot: dict[tuple[int, int], QColor] | None = None
        self._move_preview: QImage | None = None
        #: Border cells of the committed selection, traced by :func:`_rim`
        #: and redrawn as stipple; recomputed whenever the selection changes.
        self._selection_border: list[tuple[int, int]] = []
        self._grid_visible = True
        self._mirror_mode = MirrorMode.NONE
        self._foreground = QColor(Qt.GlobalColor.black)
        self._background = QColor(Qt.GlobalColor.white)
        self.setMouseTracking(True)

        self._layers.content_changed.connect(self._on_layer_content_changed)
        self._layers.visibility_changed.connect(self._on_layer_content_changed)
        self._layers.reset.connect(self._on_layers_reset)
        self._layers.selection_changed.connect(self._on_selection_changed)

    # --- public interface -------------------------------------------------

    @property
    def layers(self) -> LayerStack:
        """The layer stack displayed on this canvas."""
        return self._layers

    @property
    def block_size(self) -> int:
        """Screen pixels per image pixel for the current widget size."""
        return self._block_size

    def set_image_size(self, width: int, height: int) -> None:
        """Replace the content with new fully transparent layers."""
        self._auto_fit = True
        self._layers.set_size(width, height)

    def load_project(self, project: "fileformat.Project") -> None:
        """Show a loaded project on the canvas and re-run the auto-fit."""
        self._auto_fit = True
        self._layers.load(
            project.width, project.height, project.layers, project.active_index
        )

    def set_block_size(self, size: int) -> None:
        """Set the block size manually (clamped to the allowed range)."""
        self._block_size = max(BLOCK_SIZE_MIN, min(BLOCK_SIZE_MAX, int(size)))
        self._auto_fit = False
        self.update()

    def set_foreground_color(self, color: QColor) -> None:
        """Color painted with the left mouse button."""
        self._foreground = QColor(color)

    def set_background_color(self, color: QColor) -> None:
        """Color painted with the right mouse button."""
        self._background = QColor(color)

    @property
    def grid_visible(self) -> bool:
        """Whether the per-pixel grid is drawn (View > Show Grid)."""
        return self._grid_visible

    def set_grid_visible(self, visible: bool) -> None:
        """Show or hide the black 1 px per-pixel grid overlay."""
        if visible != self._grid_visible:
            self._grid_visible = visible
            self.update()

    @property
    def mirror_mode(self) -> MirrorMode:
        """The symmetry mode applied to painting and hover outlines."""
        return self._mirror_mode

    def set_mirror_mode(self, mode: MirrorMode) -> None:
        """Paint every stroke symmetrically according to ``mode``.

        The change applies from the next click on; a stroke already in
        progress keeps the mode it started with.
        """
        if mode != self._mirror_mode:
            self._mirror_mode = mode
            self.update()  # redraw or drop the hover ghosts

    @property
    def tool(self) -> DrawTool:
        """The drawing tool applied to subsequent clicks and drags."""
        return self._tool

    @property
    def hover_cell(self) -> tuple[int, int] | None:
        """The cell currently under the pointer, or ``None`` outside it."""
        return self._hover_cell

    def set_tool(self, tool: DrawTool) -> None:
        """Select the drawing tool; takes effect from the next stroke on.

        A paste placement waiting for its click is cancelled by the switch
        (the clipboard content itself stays available).
        """
        if tool != self._tool:
            self._tool = tool
            self._paste_active = False
            # The hover preview follows the tool: dropped for painting tools,
            # computed right away when switching to the wand over the image.
            self._update_wand_preview()
            self._update_cursor()  # hand tool shows the open-hand cursor

    @property
    def eraser_size(self) -> int:
        """Width of the erase area in cells (pencil and line ignore it)."""
        return self._erase_size

    def set_eraser_size(self, size: int) -> None:
        """Resize the erase area (clamped to 1 … 9), effective immediately.

        A stroke already in progress keeps the size captured when its
        mouse button went down; later strokes and the hover preview use
        the new value right away.
        """
        size = max(FOOTPRINT_SIZE_MIN, min(FOOTPRINT_SIZE_MAX, int(size)))
        if size != self._erase_size:
            self._erase_size = size
            self.update()  # redraw or grow/shrink the hover footprint
            self.tool_settings_changed.emit()

    @property
    def eraser_shape(self) -> EraserShape:
        """Whether the erase area is the full square or its inscribed circle."""
        return self._eraser_shape

    def toggle_eraser_shape(self) -> None:
        """Switch the erase area between square and circle (Tab key)."""
        self._eraser_shape = (
            EraserShape.CIRCLE
            if self._eraser_shape == EraserShape.SQUARE
            else EraserShape.SQUARE
        )
        self.update()  # redraw the hover footprint
        self.tool_settings_changed.emit()

    @property
    def brush_size(self) -> int:
        """Width of the brush footprint in cells (keys ``1`` … ``9``)."""
        return self._brush_size

    def set_brush_size(self, size: int) -> None:
        """Resize the brush footprint (clamped to 1 … 9), effective from the
        next stroke on; a running stroke keeps its captured size."""
        size = max(FOOTPRINT_SIZE_MIN, min(FOOTPRINT_SIZE_MAX, int(size)))
        if size != self._brush_size:
            self._brush_size = size
            self.update()  # redraw or grow/shrink the hover footprint
            self.tool_settings_changed.emit()

    @property
    def brush_shape(self) -> EraserShape:
        """Whether the brush footprint is the full square or its circle."""
        return self._brush_shape

    def toggle_brush_shape(self) -> None:
        """Switch the brush footprint between square and circle (Tab key)."""
        self._brush_shape = (
            EraserShape.CIRCLE
            if self._brush_shape == EraserShape.SQUARE
            else EraserShape.SQUARE
        )
        self.update()  # redraw the hover footprint
        self.tool_settings_changed.emit()

    @property
    def spray_size(self) -> int:
        """Width of the spray area in cells (keys ``1`` … ``9``)."""
        return self._spray_size

    def set_spray_size(self, size: int) -> None:
        """Resize the spray area (clamped to 1 … 9), effective immediately."""
        size = max(FOOTPRINT_SIZE_MIN, min(FOOTPRINT_SIZE_MAX, int(size)))
        if size != self._spray_size:
            self._spray_size = size
            self.update()  # redraw or grow/shrink the hover footprint
            self.tool_settings_changed.emit()

    @property
    def spray_shape(self) -> EraserShape:
        """Whether the spray area is the full square or its inscribed circle."""
        return self._spray_shape

    def toggle_spray_shape(self) -> None:
        """Switch the spray area between square and circle (Tab key)."""
        self._spray_shape = (
            EraserShape.CIRCLE
            if self._spray_shape == EraserShape.SQUARE
            else EraserShape.SQUARE
        )
        self.update()  # redraw the hover footprint
        self.tool_settings_changed.emit()

    @property
    def spray_density(self) -> int:
        """Dot density level of the spray tool (keys ``,`` / ``.``, 1 … 9)."""
        return self._spray_density

    def set_spray_density(self, level: int) -> None:
        """Set the spray density (clamped to 1 … 9); each footprint cell
        paints at every stroke step with probability ``level / 25``."""
        level = max(SPRAY_DENSITY_MIN, min(SPRAY_DENSITY_MAX, int(level)))
        if level != self._spray_density:
            self._spray_density = level
            self.tool_settings_changed.emit()

    @property
    def blur_size(self) -> int:
        """Width of the blur area in cells (keys ``1`` … ``9``)."""
        return self._blur_size

    def set_blur_size(self, size: int) -> None:
        """Resize the blur area (clamped to 1 … 9), effective from the next
        stroke on; a running stroke keeps its captured size."""
        size = max(FOOTPRINT_SIZE_MIN, min(FOOTPRINT_SIZE_MAX, int(size)))
        if size != self._blur_size:
            self._blur_size = size
            self.update()  # redraw or grow/shrink the hover footprint
            self.tool_settings_changed.emit()

    @property
    def blur_shape(self) -> EraserShape:
        """Whether the blur area is the full square or its inscribed circle."""
        return self._blur_shape

    def toggle_blur_shape(self) -> None:
        """Switch the blur area between square and circle (Tab key)."""
        self._blur_shape = (
            EraserShape.CIRCLE
            if self._blur_shape == EraserShape.SQUARE
            else EraserShape.SQUARE
        )
        self.update()  # redraw the hover footprint
        self.tool_settings_changed.emit()

    @property
    def blur_strength(self) -> int:
        """Blend level of the blur tool (keys ``,`` / ``.``, 1 … 9)."""
        return self._blur_strength

    def set_blur_strength(self, level: int) -> None:
        """Set the blur strength (clamped to 1 … 9); each pass blends that
        many tenths of the neighborhood average into the current color."""
        level = max(BLUR_STRENGTH_MIN, min(BLUR_STRENGTH_MAX, int(level)))
        if level != self._blur_strength:
            self._blur_strength = level
            self.tool_settings_changed.emit()

    @property
    def pattern(self) -> Pattern:
        """The active paint pattern (:data:`SOLID` means plain strokes)."""
        return self._pattern

    def set_pattern(self, pattern: Pattern) -> None:
        """Texture subsequent strokes according to ``pattern``.

        The 16x16 tile is anchored at the image origin, so every cell has
        a fixed foreground/background role; foreground cells paint with
        the button's primary color, background cells with the other one.
        """
        self._pattern = pattern

    @property
    def keep_background(self) -> bool:
        """Whether pixels in the background color stay unpainted."""
        return self._keep_background

    def set_keep_background(self, keep: bool) -> None:
        """Skip painting any pixel that would use the background color."""
        self._keep_background = bool(keep)

    @property
    def rectangle_rounding(self) -> int:
        """Corner rounding level of the rectangle tool (0 … 9 cells)."""
        return self._rect_rounding

    def set_rectangle_rounding(self, level: int) -> None:
        """Round rectangle corners by ``level`` cells (keys ``1`` … ``9``,
        ``0`` for sharp ones). A running rubber-band preview is reshaped
        immediately; after a completed rectangle the tool resets to
        :data:`RECT_ROUNDING_DEFAULT`.
        """
        level = max(0, min(RECT_ROUNDING_MAX, int(level)))
        if level != self._rect_rounding:
            self._rect_rounding = level
            self.rectangle_settings_changed.emit()
            self.update()

    @property
    def rectangle_angle(self) -> float:
        """Rectangle rotation in degrees (15° steps, wrapped to 0 … 360)."""
        return self._rect_angle

    def rotate_rectangle(self, delta_deg: float) -> None:
        """Rotate the rectangle around its center by ``delta_deg`` degrees
        (`,` / `.`); positive turns counterclockwise. Takes effect on the
        running preview; after a completed rectangle the tool resets to
        :data:`RECT_ANGLE_DEFAULT`.
        """
        self._rect_angle = (self._rect_angle + float(delta_deg)) % 360.0
        self.rectangle_settings_changed.emit()
        self.update()

    @property
    def rectangle_filled(self) -> bool:
        """Whether the rectangle is painted filled or as an outline only."""
        return self._rect_filled

    def toggle_rectangle_fill(self) -> None:
        """Switch between filled and outline-only rectangle (key ``F``).
        After a completed rectangle the tool resets to
        :data:`RECT_FILLED_DEFAULT`.
        """
        self._rect_filled = not self._rect_filled
        self.rectangle_settings_changed.emit()
        self.update()

    def _reset_rectangle_settings(self) -> None:
        """Restore the defaults every new rectangle starts with (key ``0``
        rounding, angle 0° and unfilled), called once a rectangle has been
        committed.
        """
        if (
            self._rect_rounding != RECT_ROUNDING_DEFAULT
            or self._rect_angle != RECT_ANGLE_DEFAULT
            or self._rect_filled != RECT_FILLED_DEFAULT
        ):
            self._rect_rounding = RECT_ROUNDING_DEFAULT
            self._rect_angle = RECT_ANGLE_DEFAULT
            self._rect_filled = RECT_FILLED_DEFAULT
            self.rectangle_settings_changed.emit()
            self.update()

    @property
    def oval_angle(self) -> float:
        """Oval rotation in degrees (15° steps, wrapped to 0 … 360)."""
        return self._oval_angle

    def rotate_oval(self, delta_deg: float) -> None:
        """Rotate the oval around its center by ``delta_deg`` degrees
        (`,` / `.`); positive turns counterclockwise. Takes effect on the
        running preview; after a completed oval the tool resets to
        :data:`OVAL_ANGLE_DEFAULT`.
        """
        self._oval_angle = (self._oval_angle + float(delta_deg)) % 360.0
        self.oval_settings_changed.emit()
        self.update()

    @property
    def oval_filled(self) -> bool:
        """Whether the oval is painted filled or as an outline only."""
        return self._oval_filled

    def toggle_oval_fill(self) -> None:
        """Switch between filled and outline-only oval (key ``F``).
        After a completed oval the tool resets to :data:`OVAL_FILLED_DEFAULT`.
        """
        self._oval_filled = not self._oval_filled
        self.oval_settings_changed.emit()
        self.update()

    def _reset_oval_settings(self) -> None:
        """Restore the defaults every new oval starts with (angle 0° and
        unfilled), called once an oval has been committed.
        """
        if (
            self._oval_angle != OVAL_ANGLE_DEFAULT
            or self._oval_filled != OVAL_FILLED_DEFAULT
        ):
            self._oval_angle = OVAL_ANGLE_DEFAULT
            self._oval_filled = OVAL_FILLED_DEFAULT
            self.oval_settings_changed.emit()
            self.update()

    @property
    def gradient_patterned(self) -> bool:
        """Whether the gradient dithers to fg/bg only instead of blending."""
        return self._gradient_patterned

    def toggle_gradient_pattern(self) -> None:
        """Switch between smooth blending and two-color Bayer dithering
        (key ``F``). Takes effect on the running preview; after a completed
        gradient the tool resets to :data:`GRADIENT_PATTERNED_DEFAULT`.
        """
        self._gradient_patterned = not self._gradient_patterned
        self.gradient_settings_changed.emit()
        self.update()

    def _reset_gradient_settings(self) -> None:
        """Restore smooth blending, the mode every new gradient starts with,
        called once a gradient has been committed.
        """
        if self._gradient_patterned != GRADIENT_PATTERNED_DEFAULT:
            self._gradient_patterned = GRADIENT_PATTERNED_DEFAULT
            self.gradient_settings_changed.emit()
            self.update()

    @property
    def radial_patterned(self) -> bool:
        """Whether the radial gradient dithers to fg/bg only instead of blending."""
        return self._radial_patterned

    def toggle_radial_pattern(self) -> None:
        """Switch the radial gradient between smooth blending and two-color
        Bayer dithering (its own key ``F``). Takes effect on the running
        preview; after a completed radial gradient the tool resets to
        :data:`RADIAL_PATTERNED_DEFAULT`.
        """
        self._radial_patterned = not self._radial_patterned
        self.radial_settings_changed.emit()
        self.update()

    @property
    def radial_angle(self) -> float:
        """Radial gradient rotation in degrees (15° steps, wrapped to 0 … 360)."""
        return self._radial_angle

    def rotate_radial(self, delta_deg: float) -> None:
        """Rotate the radial gradient around its center by ``delta_deg``
        degrees (keys ``,`` / ``.``), positive turning counterclockwise on
        screen — boundary and ramp contours turn together. Takes effect on
        the running preview; after a completed radial gradient the tool
        resets to :data:`RADIAL_ANGLE_DEFAULT`.
        """
        self._radial_angle = (self._radial_angle + float(delta_deg)) % 360.0
        self.radial_settings_changed.emit()
        self.update()

    def _reset_radial_settings(self) -> None:
        """Restore the defaults every new radial gradient starts with
        (smooth blending and angle 0°), called once one has been committed.
        """
        if (
            self._radial_patterned != RADIAL_PATTERNED_DEFAULT
            or self._radial_angle != RADIAL_ANGLE_DEFAULT
        ):
            self._radial_patterned = RADIAL_PATTERNED_DEFAULT
            self._radial_angle = RADIAL_ANGLE_DEFAULT
            self.radial_settings_changed.emit()
            self.update()

    @property
    def wand_strength(self) -> int:
        """Color tolerance level of the color select tool (keys ``0`` … ``9``)."""
        return self._wand_strength

    def set_wand_strength(self, level: int) -> None:
        """Set the color select strength (clamped to 0 … 9), effective
        immediately for the next click and the running hover preview.
        Unlike the shape tools' settings it persists across selections.
        """
        level = max(WAND_STRENGTH_MIN, min(WAND_STRENGTH_MAX, int(level)))
        if level != self._wand_strength:
            self._wand_strength = level
            self._update_wand_preview()
            self.tool_settings_changed.emit()

    @property
    def replace_strength(self) -> int:
        """Color tolerance level of the color replace tool (keys ``0`` … ``9``)."""
        return self._replace_strength

    def set_replace_strength(self, level: int) -> None:
        """Set the color replace strength (clamped to 0 … 9), effective from
        the next click on; like the wand's it persists across replacements."""
        level = max(REPLACE_STRENGTH_MIN, min(REPLACE_STRENGTH_MAX, int(level)))
        if level != self._replace_strength:
            self._replace_strength = level
            self.tool_settings_changed.emit()

    # --- selection -----------------------------------------------------------

    @property
    def selection(self) -> frozenset[tuple[int, int]] | None:
        """The selected cells (see :attr:`LayerStack.selection`), or ``None``."""
        return self._layers.selection

    def rotate_selection(self, delta_deg: float) -> None:
        """Rotate the selection being dragged (rectangle or oval) by
        ``delta_deg`` degrees (`,` / `.`); positive turns counterclockwise.
        Takes effect on the running preview; after a committed selection
        the tool resets to :data:`SELECT_ANGLE_DEFAULT`. Already committed
        selections keep their shape — rotate them by selecting again.
        """
        self._sel_angle = (self._sel_angle + float(delta_deg)) % 360.0
        self.update()

    def select_layer_pixels(self) -> None:
        """Select every painted cell of the active layer (``Ctrl+A``).

        All cells with a non-zero alpha count, semi-transparent ones
        included — hidden layers' content is selectable too. An empty
        active layer leaves nothing selected (:meth:`set_selection`
        normalizes the empty set to no selection), and like every other
        selection change this replaces whatever was selected before; it
        changes no pixels, so no undo entry either.
        """
        layers = self._layers
        if not layers.is_ready:
            return
        image = layers.layer(layers.active_index).image
        painted = frozenset(
            (col, row)
            for row in range(image.height())
            for col in range(image.width())
            if image.pixelColor(col, row).alpha() > 0
        )
        layers.set_selection(painted)

    def invert_selection(self) -> None:
        """Swap selected and unselected cells over the whole image.

        The complement of a rotated rectangle is not a rectangle, which is
        why selections are cell sets: inverting is a plain set difference.
        Inverting with nothing selected selects the entire image; doing it
        twice restores the original selection.
        """
        layers = self._layers
        if not layers.is_ready:
            return
        all_cells = {
            (col, row) for row in range(layers.height) for col in range(layers.width)
        }
        layers.set_selection(all_cells - set(layers.selection or ()))

    def clear_selection(self) -> None:
        """Deselect everything (``Esc`` / right-click / menu item)."""
        self._layers.set_selection(None)

    @property
    def has_clipboard(self) -> bool:
        """Whether copied content is waiting to be pasted."""
        return self._clipboard is not None

    def copy_selection(self) -> bool:
        """Copy the selected cells of the active layer to the clipboard.

        The crop covers the selection's bounding box plus its mask, so a
        rotated or inverted shape survives; fully transparent cells are
        captured too and simply skipped when pasting. Returns ``False``
        (and changes nothing) without a selection.
        """
        layers = self._layers
        if not layers.is_ready or not layers.selection:
            return False
        cells = layers.selection
        x0 = min(cell[0] for cell in cells)
        y0 = min(cell[1] for cell in cells)
        x1 = max(cell[0] for cell in cells)
        y1 = max(cell[1] for cell in cells)
        image = QImage(
            x1 - x0 + 1, y1 - y0 + 1, QImage.Format.Format_ARGB32_Premultiplied
        )
        image.fill(TRANSPARENT)
        source = layers.layer(layers.active_index).image
        local: set[tuple[int, int]] = set()
        for col, row in cells:
            image.setPixelColor(col - x0, row - y0, source.pixelColor(col, row))
            local.add((col - x0, row - y0))
        self._clipboard = _ClipboardContent(
            bbox=QRect(x0, y0, x1 - x0 + 1, y1 - y0 + 1),
            image=image,
            cells=frozenset(local),
        )
        return True

    def cut_selection(self) -> bool:
        """Copy the selection and erase those cells from the active layer.

        The erasure is one undo step; pixels already transparent are
        skipped so a cut over empty canvas adds no empty history entry.
        """
        layers = self._layers
        if not self.copy_selection():
            return False
        image = layers.layer(layers.active_index).image
        layers.begin_edit()
        for col, row in layers.selection:
            if image.pixelColor(col, row) != TRANSPARENT:
                layers.paint_pixel(col, row, TRANSPARENT)
        layers.end_edit()
        return True

    def paste_clipboard(self) -> bool:
        """Start placing the clipboard content under the cursor.

        The copy then follows the pointer as a translucent preview until a
        left click commits it (one undo step, clipped to image bounds and
        to the active selection) or ``Esc`` / right-click / a tool switch
        cancels. Returns ``False`` when the clipboard is empty.
        """
        if self._clipboard is None or not self._layers.is_ready:
            return False
        self._paste_active = True
        self.update()
        return True

    def handle_escape(self) -> None:
        """Cancel the pending operation, or deselect when nothing runs.

        Priority: an in-progress selection drag is dropped without
        committing, then a running move drag, then a waiting paste
        placement; with none of them pending, ``Esc`` clears the
        selection itself.
        """
        if self._sel_start is not None:
            self._abort_selection_drag()
        elif self._move_press_pos is not None:
            self._finish_move_drag(commit=False)
        elif self._paste_active:
            self._paste_active = False
            self.update()
        else:
            self.clear_selection()

    # --- internals ---------------------------------------------------------

    def _on_layer_content_changed(self, index: int) -> None:
        if self._wand_preview is not None:
            # Sampled colors may have changed (e.g. a paste committed while
            # the wand was active); recompute instead of just repainting.
            self._update_wand_preview()
        else:
            self.update()

    def _on_layers_reset(self) -> None:
        self._painted_cell = None
        self._abort_selection_drag()
        self._finish_move_drag(commit=False)
        self._paste_active = False
        self._wand_preview = None
        # A fresh document always starts centered again.
        self._view_offset = QPoint(0, 0)
        self._pan_anchor = None
        if self._hover_cell is not None:
            # The old hover position is meaningless for the new image.
            self._hover_cell = None
            self.hover_changed.emit(None)
        self._update_block_size()
        self.update()

    def _on_selection_changed(self) -> None:
        """Re-trace the stipple border whenever the selected cells change."""
        cells = self._layers.selection
        self._selection_border = _rim(sorted(cells)) if cells else []
        self.update()

    # --- selection drags ------------------------------------------------------

    def _sel_endpoint(self) -> tuple[int, int] | None:
        """The effective selection preview endpoint, Shift-snapped to a square."""
        if self._sel_start is None or self._sel_raw_end is None:
            return None
        if self._sel_shift:
            return _snap_circle_endpoint(self._sel_start, self._sel_raw_end)
        return self._sel_raw_end

    def _selection_drag_cells(self) -> list[tuple[int, int]]:
        """The image cells covered by the running selection drag.

        Uses the very same rasterization as the matching painting tool —
        a sharp filled rectangle or a filled ellipse at the current
        rotation, picked by ``_sel_tool`` — so what the stipple preview
        traces is exactly what gets selected on release.
        """
        end = self._sel_endpoint()
        if self._sel_start is None or end is None:
            return []
        if self._sel_tool == DrawTool.OVAL_SELECT:
            cells = _ellipse_cells(self._sel_start, end, self._sel_angle, True)
        else:
            cells = _rectangle_cells(
                self._sel_start, end, 0, self._sel_angle, filled=True
            )
        return [cell for cell in cells if self._in_image(cell)]

    def _abort_selection_drag(self) -> None:
        """Drop a running selection drag without committing it."""
        if self._sel_start is not None:
            self._sel_start = None
            self._sel_raw_end = None
            self._sel_angle = SELECT_ANGLE_DEFAULT
            self.update()

    def _commit_selection_drag(self) -> None:
        """Select the cells the rubber band covers; a click without any
        movement instead clears the selection (the classic deselect click).
        """
        start = self._sel_start
        end = self._sel_endpoint()
        cells = frozenset(self._selection_drag_cells())
        self._abort_selection_drag()
        if start is None or end is None:
            return
        if end == start:
            self._layers.set_selection(None)
        else:
            self._layers.set_selection(cells)

    # --- color selection (wand) -----------------------------------------------

    def _wand_region(self, cell: tuple[int, int]) -> frozenset[tuple[int, int]]:
        """All cells a wand click on ``cell`` would select.

        The 4-connected region growing from ``cell`` over the active layer
        while its colors stay within the current strength's tolerance of
        the clicked color (see :func:`_flood_fill_cells`). Like every
        selection tool the wand ignores an already active selection —
        it is about to change it.
        """
        layers = self._layers
        image = layers.layer(layers.active_index).image

        def color_at(target: tuple[int, int]) -> QColor:
            return image.pixelColor(*target)

        return frozenset(
            _flood_fill_cells(
                layers.width,
                layers.height,
                cell,
                color_at,
                _color_tolerance(self._wand_strength),
            )
        )

    def _update_wand_preview(self) -> None:
        """Recompute the wand's hover preview, or drop it when the tool,
        the pointer or the image state no longer calls for one."""
        if (
            self._tool == DrawTool.COLOR_SELECT
            and self._hover_cell is not None
            and self._layers.is_ready
        ):
            self._wand_preview = self._wand_region(self._hover_cell)
        else:
            self._wand_preview = None
        self.update()

    # --- color replace ----------------------------------------------------------

    def _commit_color_replace(
        self, cell: tuple[int, int], is_background: bool
    ) -> None:
        """Replace every matching pixel of the active layer in one step.

        The clicked cell's color is the sample; every cell of the *whole*
        active layer within the current strength's tolerance of it (see
        :func:`_color_tolerance`) becomes the plain foreground color — or
        the background one on the right button, no pattern texture. All
        matches are collected before anything is painted, so replacements
        never feed on their own output mid-scan, and cells already holding
        the new color are skipped: a replace that changes nothing leaves no
        empty undo step. With an active selection the click must land
        inside it (like the bucket fill) and only selected cells change;
        mirror modes are moot here since the whole layer is in scope.
        """
        layers = self._layers
        if layers.selection is not None and cell not in layers.selection:
            return  # clicks outside the selection replace nothing
        image = layers.layer(layers.active_index).image
        target = image.pixelColor(*cell)
        replacement = self._background if is_background else self._foreground
        tolerance = _color_tolerance(self._replace_strength)
        matches: list[tuple[int, int]] = []
        for row in range(layers.height):
            for col in range(layers.width):
                current = image.pixelColor(col, row)
                if (
                    current != replacement
                    and _color_distance(current, target) <= tolerance
                ):
                    matches.append((col, row))
        if not matches:
            return  # nothing changes -> no empty undo entry
        layers.begin_edit()
        for col, row in matches:
            self._layers.paint_pixel(col, row, replacement)
        layers.end_edit()

    # --- clipboard and paste --------------------------------------------------

    def _paste_origin(self, cell: tuple[int, int]) -> tuple[int, int]:
        """The image cell that lands under the cursor while pasting.

        The clipboard crop is centered on the hovered cell (its middle
        goes where the pointer is), matching how the shape tools place
        their center-based geometry.
        """
        assert self._clipboard is not None
        return (
            cell[0] - self._clipboard.bbox.width() // 2,
            cell[1] - self._clipboard.bbox.height() // 2,
        )

    def _commit_paste(self, cell: tuple[int, int]) -> None:
        """Paint the clipboard at its current placement — one undo step.

        Cells that would land outside the image are skipped right here —
        exactly what the translucent preview showed — rather than left to
        :class:`QImage`'s silent rejection of out-of-range writes, and
        those outside an active selection are refused by
        :meth:`paint_pixel`; fully transparent clipboard pixels (empty
        canvas was copied) paint nothing, so pasting never erases content
        below it silently.
        """
        content = self._clipboard
        if content is None:
            return
        origin = self._paste_origin(cell)
        self._layers.begin_edit()
        for lx, ly in content.cells:
            target = (origin[0] + lx, origin[1] + ly)
            if not self._in_image(target):
                continue  # clipped at the image edge, like the preview
            color = content.image.pixelColor(lx, ly)
            if color.alpha() == 0:
                continue
            self._layers.paint_pixel(*target, color)
        self._layers.end_edit()
        self._paste_active = False
        self.update()

    # --- move tool ------------------------------------------------------------

    def _begin_move_drag(self, pos: QPoint) -> None:
        """Grab the movable pixels of the active layer and start dragging.

        The snapshot holds every non-transparent grabbed cell — the
        selection's inside when one is active, the whole image otherwise —
        with its color; a hidden or fully transparent layer therefore
        grabs nothing and starts no drag at all. Like the paste placement,
        no pixel is written before the release commits (or ``Esc`` drops)
        the drag.
        """
        layers = self._layers
        active = layers.layer(layers.active_index)
        if not active.visible:
            return
        selection = layers.selection
        candidates = (
            ((col, row) for row in range(layers.height) for col in range(layers.width))
            if selection is None
            else selection
        )
        snapshot: dict[tuple[int, int], QColor] = {}
        for cell in candidates:
            color = active.image.pixelColor(*cell)
            if color.alpha():
                snapshot[cell] = color
        if not snapshot:
            return  # nothing painted where the tool could grab — no drag
        self._move_press_pos = pos
        self._move_shift = False
        self._move_offset = (0, 0)
        self._move_snapshot = snapshot
        self._move_preview = None

    def _move_offset_for(self, pos: QPoint) -> tuple[int, int]:
        """The whole-cell offset of the running move drag at ``pos``.

        The screen delta from the press point is rounded to cells so the
        content always lands back on the pixel grid; Shift keeps only the
        dominant axis, constraining the drag to exactly horizontal or
        vertical. Unlike cell mapping the pointer may leave the image —
        content can be dragged past an edge, clipped there like everywhere.
        """
        assert self._move_press_pos is not None
        dx = round((pos.x() - self._move_press_pos.x()) / self._block_size)
        dy = round((pos.y() - self._move_press_pos.y()) / self._block_size)
        if self._move_shift:
            if abs(dx) >= abs(dy):
                dy = 0
            else:
                dx = 0
        return (dx, dy)

    def _move_preview_layer(self) -> QImage:
        """A copy of the active layer with the grabbed content at its offset.

        Every snapshot cell is cleared first, then painted at the current
        offset — skipping targets beyond the image bounds or outside an
        active selection, exactly as committing does — so compositing this
        in place of the live layer shows precisely what releasing produces:
        vacated cells reveal the layers below, moved content sits opaquely
        where it will end up.
        """
        layers = self._layers
        preview = QImage(layers.layer(layers.active_index).image)
        snapshot = self._move_snapshot or {}
        for cell in snapshot:
            preview.setPixelColor(*cell, TRANSPARENT)
        dx, dy = self._move_offset
        selection = layers.selection
        for (col, row), color in snapshot.items():
            target = (col + dx, row + dy)
            if not 0 <= target[0] < layers.width or not 0 <= target[1] < layers.height:
                continue
            if selection is not None and target not in selection:
                continue
            preview.setPixelColor(*target, color)
        return preview

    def _commit_move(self) -> None:
        """Apply the grabbed content at its offset — one undo step.

        The final color of every affected cell (cleared source, repainted
        target where they overlap) is computed first and compared against
        the live image; only differing pixels are written, so a drag
        released without movement — or shifting an evenly patterned area
        onto itself — leaves no empty undo entry. Bounds and selection
        were previewed the same way: out-of-bounds targets never enter
        the map, cells outside an active selection are refused here just
        as :meth:`paint_pixel` would refuse them.
        """
        snapshot = self._move_snapshot
        if snapshot is None:
            return
        layers = self._layers
        image = layers.layer(layers.active_index).image
        dx, dy = self._move_offset
        final: dict[tuple[int, int], QColor] = {cell: TRANSPARENT for cell in snapshot}
        selection = layers.selection
        for (col, row), color in snapshot.items():
            target = (col + dx, row + dy)
            if not 0 <= target[0] < layers.width or not 0 <= target[1] < layers.height:
                continue
            if selection is not None and target not in selection:
                continue
            final[target] = color
        changed = [
            (cell, color)
            for cell, color in final.items()
            if image.pixelColor(*cell) != color
        ]
        if not changed:
            return  # nothing actually moves -> no empty undo entry
        layers.begin_edit()
        for cell, color in changed:
            layers.paint_pixel(*cell, color)
        layers.end_edit()

    def _finish_move_drag(self, commit: bool) -> None:
        """End a running move drag; ``commit`` applies it, else drop it.

        Safe to call when no drag is active — the reset paths do so — and
        always repaints, both to clear the preview and to show the
        committed pixels.
        """
        if self._move_press_pos is not None and commit:
            self._commit_move()
        self._move_press_pos = None
        self._move_shift = False
        self._move_offset = (0, 0)
        self._move_snapshot = None
        self._move_preview = None
        self.update()

    def _draw_selection_stipple(
        self, painter: QPainter, cells: list[tuple[int, int]]
    ) -> None:
        """Mark ``cells`` with the alternating black/white selection border.

        At normal zoom each cell gets a one-pixel frame in the parity
        color, so neighboring ants alternate; at tiny block sizes a frame
        would collapse into nothing, so those cells are filled instead.
        """
        fill = self._block_size < 3
        for col, row in cells:
            rect = self._cell_screen_rect((col, row))
            color = SELECTION_ANT_LIGHT if (col + row) % 2 else SELECTION_ANT_DARK
            if fill:
                painter.fillRect(rect, color)
            else:
                painter.setPen(QPen(color))
                painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def _mirrored_cells(
        self, cell: tuple[int, int], mode: MirrorMode | None = None
    ) -> list[tuple[int, int]]:
        """All cells painted together with ``cell`` under the mirror mode.

        Reflections happen around the image center (between pixels for
        even dimensions). In :attr:`MirrorMode.DIAGONAL_45` the diagonals
        can carry copies off a non-square image; those are skipped. The
        result is deduplicated, ``cell`` itself first. With ``mode``
        given, that mode is used instead of the canvas' current one.
        """
        x, y = cell
        mode = self._mirror_mode if mode is None else mode
        if mode == MirrorMode.NONE or not self._layers.is_ready:
            return [cell]
        w, h = self._layers.width, self._layers.height
        cx, cy = (w - 1) / 2, (h - 1) / 2
        dx, dy = x - cx, y - cy
        if mode == MirrorMode.HORIZONTAL:
            offsets = [(dx, dy), (-dx, dy)]
        elif mode == MirrorMode.VERTICAL:
            offsets = [(dx, dy), (dx, -dy)]
        elif mode == MirrorMode.BOTH:
            offsets = [(dx, dy), (-dx, dy), (dx, -dy), (-dx, -dy)]
        else:  # MirrorMode.DIAGONAL_45: the full dihedral group D4
            offsets = [
                (dx, dy),
                (-dx, dy),
                (dx, -dy),
                (-dx, -dy),
                (dy, dx),
                (-dy, dx),
                (dy, -dx),
                (-dy, -dx),
            ]
        cells: list[tuple[int, int]] = []
        for ox, oy in offsets:
            mirror = (round(cx + ox), round(cy + oy))
            if (
                0 <= mirror[0] < w
                and 0 <= mirror[1] < h
                and mirror not in cells
            ):
                cells.append(mirror)
        return cells

    def _brush_offsets(self, size: int, shape: EraserShape) -> list[tuple[int, int]]:
        """The brush footprint as ``(dx, dy)`` offsets around a center cell.

        The bounding box spans ``size`` cells in each direction, centered
        on the cursor cell (even sizes: centered on the corner where the
        four middle cells meet). ``CIRCLE`` keeps only the cells whose
        center lies within radius ``size / 2`` of that point; doubling
        all coordinates keeps the comparison exact integer arithmetic.
        """
        off = size // 2
        center2 = size - 2 * off  # doubled coordinate of the brush center
        cells: list[tuple[int, int]] = []
        for dy in range(-off, size - off):
            ty = 2 * dy + 1 - center2
            for dx in range(-off, size - off):
                tx = 2 * dx + 1 - center2
                if shape == EraserShape.SQUARE or tx * tx + ty * ty <= size * size:
                    cells.append((dx, dy))
        return cells

    def _brush_cells(
        self, cell: tuple[int, int], size: int, shape: EraserShape
    ) -> list[tuple[int, int]]:
        """The image cells of the brush footprint centered on ``cell``.

        Not clipped to the image bounds; callers filter with
        :meth:`_in_image` because painting outside would be ignored by
        the layer but still count as a change.
        """
        x, y = cell
        return [
            (x + dx, y + dy)
            for dx, dy in self._brush_offsets(size, shape)
        ]

    def _hover_footprint(self, cell: tuple[int, int]) -> list[tuple[int, int]]:
        """Every cell the current tool would affect under ``cell``.

        Pencil and line outline just the mirror copies; eraser, brush,
        spray and blur add their whole (square or circular) footprint
        area, dropped where it would hang over the image edge.
        Footprint/mirror duplicates collapse to a single outline.
        """
        footprints = {
            DrawTool.ERASER: (self._erase_size, self._eraser_shape),
            DrawTool.BRUSH: (self._brush_size, self._brush_shape),
            DrawTool.SPRAY: (self._spray_size, self._spray_shape),
            DrawTool.BLUR: (self._blur_size, self._blur_shape),
        }
        footprint = footprints.get(self._tool)
        if footprint is None or footprint[0] == 1:
            return self._mirrored_cells(cell)
        cells: list[tuple[int, int]] = []
        for brush_cell in self._brush_cells(cell, *footprint):
            if not self._in_image(brush_cell):
                continue
            for mirrored in self._mirrored_cells(brush_cell):
                if mirrored not in cells:
                    cells.append(mirrored)
        return cells

    def _stroke_color(self, cell: tuple[int, int]) -> QColor | None:
        """The color ``cell`` gets in the running stroke, or ``None``.

        ``None`` means the cell stays untouched: no pressed button, or a
        background-colored pixel while "keep background" is active. The
        pattern maps every cell to a color role: foreground cells take
        the button's primary color, background cells the other one — so
        the right button swaps the palette colors.
        """
        if self._paint_button == Qt.MouseButton.LeftButton:
            primary, secondary = self._foreground, self._background
        elif self._paint_button == Qt.MouseButton.RightButton:
            primary, secondary = self._background, self._foreground
        else:
            return None
        color = (
            primary
            if self._stroke_pattern.is_foreground(*cell)
            else secondary
        )
        if self._stroke_keep_background and color == self._background:
            return None
        return color

    def _gradient_color(
        self, cell: tuple[int, int], t: float, patterned: bool
    ) -> QColor | None:
        """The gradient color of ``cell`` at ramp value ``t``, or ``None``.

        Shared by the linear and the radial gradient tool; ``patterned``
        selects their respective smooth-vs-dither mode. Value 0 sits at
        the ramp start (the drag's start point, or the ellipse center) and
        takes the foreground color, value 1 at the end (drag end point, or
        the ellipse rim) the background one — the right mouse button swaps
        the two endpoints. Smooth mode blends linearly in RGB; pattern mode
        keeps only the pure palette colors, deciding per cell against its
        Bayer dither threshold (see :func:`_bayer_threshold`). "Keep
        background" skips every cell resolving to the exact background
        color, just like the other tools' strokes.
        """
        if self._paint_button == Qt.MouseButton.LeftButton:
            primary, secondary = self._foreground, self._background
        elif self._paint_button == Qt.MouseButton.RightButton:
            primary, secondary = self._background, self._foreground
        else:
            return None
        if patterned:
            color = primary if t <= _bayer_threshold(*cell) else secondary
        else:

            def mix(a: int, b: int) -> int:
                return round(a + (b - a) * t)

            color = QColor(
                mix(primary.red(), secondary.red()),
                mix(primary.green(), secondary.green()),
                mix(primary.blue(), secondary.blue()),
            )
        if self._stroke_keep_background and color == self._background:
            return None
        return color

    def _in_image(self, cell: tuple[int, int]) -> bool:
        """Whether ``cell`` lies inside the (ready) image bounds."""
        return (
            self._layers.is_ready
            and 0 <= cell[0] < self._layers.width
            and 0 <= cell[1] < self._layers.height
        )

    def _composited(self, active_override: QImage | None = None) -> QImage:
        """The visible layers merged bottom-up, exactly as they are drawn.

        Shared by :meth:`paintEvent` and the color picker so what the
        eyedropper samples is precisely what is on screen — hidden layers
        included not at all, semi-transparent ones alpha-blended; without
        an override this is :meth:`LayerStack.flatten`, the very image
        the PNG export writes. With ``active_override`` given, that image
        stands in for the active layer's pixels (the move tool's live
        preview, which composites its result without touching the live
        layer).
        """
        if active_override is None:
            return self._layers.flatten()
        composite = QImage(
            self._layers.width,
            self._layers.height,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        composite.fill(Qt.GlobalColor.transparent)
        merge = QPainter(composite)
        for index in range(LAYER_COUNT):
            layer = self._layers.layer(index)
            if layer.visible:
                image = layer.image
                if index == self._layers.active_index:
                    image = active_override
                merge.drawImage(0, 0, image)
        merge.end()
        return composite

    def view_color(self, cell: tuple[int, int]) -> QColor:
        """The composited color of ``cell``, as the color picker sees it.

        Fully transparent where no visible layer paints (the gray canvas
        backdrop is not a color to pick). Public for the toolbar's hover
        readout while the picker is active.
        """
        return self._composited().pixelColor(*cell)

    def _paint_cell(self, cell: tuple[int, int]) -> None:
        """Paint ``cell`` on the active layer with the stroke's tool.

        The stroke keeps the tool it started with; the line tool commits
        its preview only on release and never paints through here.
        """
        if self._stroke_tool == DrawTool.PENCIL:
            self._paint_cell_pencil(cell)
        elif self._stroke_tool == DrawTool.BRUSH:
            self._paint_cell_brush(cell)
        elif self._stroke_tool == DrawTool.SPRAY:
            self._paint_cell_spray(cell)
        elif self._stroke_tool == DrawTool.ERASER:
            self._paint_cell_eraser(cell)
        elif self._stroke_tool == DrawTool.BLUR:
            self._paint_cell_blur(cell)
        elif self._stroke_tool == DrawTool.FILL:
            self._paint_cell_fill(cell)

    def _paint_cell_pencil(self, cell: tuple[int, int]) -> None:
        """Pencil: paint ``cell`` and its mirrors in the stroke's colors.

        Fast pointer moves deliver sparse events, so instead of just the
        target cell the whole Bresenham line from the previously painted
        cell is filled — no gaps between event positions. Both endpoints
        are always inside the image (``_cell_at`` filters the events and
        an image rectangle is convex), hence every interpolated step is
        too.
        """
        start = cell if self._painted_cell is None else self._painted_cell
        for step in _line_cells(start, cell):
            color = self._stroke_color(step)
            if color is None:
                continue
            for target in self._mirrored_cells(step, mode=self._stroke_mirror_mode):
                self._layers.paint_pixel(*target, color)
        # Track the stroke position even when every pixel of this step was
        # skipped (keep background, hidden layer), so interpolation and
        # move deduplication keep working.
        self._painted_cell = cell

    def _paint_cell_brush(self, cell: tuple[int, int]) -> None:
        """Brush: paint the footprint along the stroke's path.

        The painting twin of the eraser: every footprint cell of every
        interpolated path point takes its color from :meth:`_stroke_color`
        — so pattern roles (anchored at the image origin), "keep
        background" and the right-button swap all apply per cell —
        together with its mirror copies. Cells hanging over an image edge
        are skipped; selection borders are enforced by ``paint_pixel``.
        """
        start = cell if self._painted_cell is None else self._painted_cell
        for step in _line_cells(start, cell):
            for brush_cell in self._brush_cells(
                step, self._stroke_brush_size, self._stroke_brush_shape
            ):
                if not self._in_image(brush_cell):
                    continue
                color = self._stroke_color(brush_cell)
                if color is None:
                    continue  # keep background skips this cell
                for target in self._mirrored_cells(
                    brush_cell, mode=self._stroke_mirror_mode
                ):
                    self._layers.paint_pixel(*target, color)
        self._painted_cell = cell

    def _paint_cell_spray(self, cell: tuple[int, int]) -> None:
        """Spray: scatter random dots over the footprint along the path.

        At every interpolated path point each footprint cell paints with
        probability ``density / SPRAY_DENSITY_SPAN``, so slower strokes
        get denser — like a real airbrush. Colors follow the stroke's
        pattern and button exactly as the brush tool's, mirrors included;
        randomness needs no undo care since history snapshots pixels.
        """
        start = cell if self._painted_cell is None else self._painted_cell
        probability = self._stroke_spray_density / SPRAY_DENSITY_SPAN
        for step in _line_cells(start, cell):
            for brush_cell in self._brush_cells(
                step, self._stroke_spray_size, self._stroke_spray_shape
            ):
                if not self._in_image(brush_cell):
                    continue
                if random.random() >= probability:
                    continue
                color = self._stroke_color(brush_cell)
                if color is None:
                    continue  # keep background skips this cell
                for target in self._mirrored_cells(
                    brush_cell, mode=self._stroke_mirror_mode
                ):
                    self._layers.paint_pixel(*target, color)
        self._painted_cell = cell

    def _paint_cell_eraser(self, cell: tuple[int, int]) -> None:
        """Eraser: clear the brush footprint along the stroke's path.

        Like the pencil, fast pointer moves are interpolated with a
        Bresenham line so drags leave no gaps. Every footprint cell of
        every path point becomes fully transparent — together with its
        mirror copies — and pixels already outside the image are skipped
        where the area hangs over an edge. Pattern and "keep background"
        do not apply; both mouse buttons erase alike.
        """
        start = cell if self._painted_cell is None else self._painted_cell
        for step in _line_cells(start, cell):
            for brush_cell in self._brush_cells(
                step, self._stroke_erase_size, self._stroke_eraser_shape
            ):
                if not self._in_image(brush_cell):
                    continue
                for target in self._mirrored_cells(
                    brush_cell, mode=self._stroke_mirror_mode
                ):
                    self._layers.paint_pixel(*target, TRANSPARENT)
        self._painted_cell = cell

    def _paint_cell_blur(self, cell: tuple[int, int]) -> None:
        """Blur: smooth the stroke region with a soft radial-decay kernel.

        The stroke path is interpolated like the eraser's and mirrored
        first; every reached cell — and everything within the kernel's
        reach — is averaged over its neighbourhood with weights that decay
        geometrically outward (see :func:`_blur_kernel`). The normalized
        kernel leaves solid areas exactly as they are, while a lone pixel
        spreads into a smooth pyramid: a softened core, roughly halved
        flanks per cell and a gentle tail instead of a hard-edged smudge.
        The tool's strength blends between the current pixels and that
        smoothed result — quadratically, so low levels barely touch
        anything while level 9 applies the full gradient.

        All reads come from one snapshot taken before the event applies,
        so write order never matters within a step; fully transparent
        cells participate in the average with alpha 0, and colors are
        blended premultiplied so semi-transparent fringes stay true.
        Cells whose taps reach outside the image renormalize over the
        remaining ones (edge pixels keep their color rather than fading
        toward transparency). Blurring a size-1 area is a no-op and opens
        no undo entry; cells already holding the result are skipped, and
        writes go through ``paint_pixel``, so an active selection clips
        them exactly like every other painting tool. Drag back over a
        spot and the smoothing accumulates, adding softness.
        """
        size = self._stroke_blur_size
        if size < 2:
            return  # nothing to smooth -> no-op, no empty undo entry
        layers = self._layers
        image = layers.layer(layers.active_index).image
        source = QImage(image)  # copy-on-write snapshot for all reads
        radius = max(1, size - 2)
        kernel = _blur_kernel(radius, self._stroke_blur_shape)
        start = cell if self._painted_cell is None else self._painted_cell
        # Seed cells: every interpolated path point plus its mirror copies.
        seeds: set[tuple[int, int]] = set()
        for step in _line_cells(start, cell):
            seeds.update(self._mirrored_cells(step, mode=self._stroke_mirror_mode))
        # Write targets: cells the kernel can visibly change from a seed.
        targets: set[tuple[int, int]] = set()
        for sx, sy in seeds:
            for ty in range(max(0, sy - radius), min(image.height(), sy + radius + 1)):
                for tx in range(
                    max(0, sx - radius), min(image.width(), sx + radius + 1)
                ):
                    targets.add((tx, ty))
        # Quadratic strength curve: gentle nudges at low levels, the full
        # smoothed gradient at level 9.
        blend = (self._stroke_blur_strength / BLUR_STRENGTH_MAX) ** 2
        for tx, ty in sorted(targets):
            # Weighted neighbourhood average in premultiplied space so
            # semi-transparent fringes keep true colors; taps outside the
            # image drop out and the rest renormalizes.
            used = 0.0
            avg_a = 0.0
            avg_r = avg_g = avg_b = 0.0
            for dx, dy, weight in kernel:
                sx, sy = tx + dx, ty + dy
                if not (0 <= sx < image.width() and 0 <= sy < image.height()):
                    continue
                color = source.pixelColor(sx, sy)
                alpha = color.alpha()
                used += weight
                avg_a += alpha * weight
                avg_r += color.red() * alpha * weight / 255.0
                avg_g += color.green() * alpha * weight / 255.0
                avg_b += color.blue() * alpha * weight / 255.0
            if used <= 0.0:
                continue
            avg_a /= used
            avg_r /= used
            avg_g /= used
            avg_b /= used
            current = image.pixelColor(tx, ty)
            cur_a = current.alpha()
            result_a = cur_a + (avg_a - cur_a) * blend
            if result_a <= 0.5:
                new_color = TRANSPARENT
            else:
                cur_r = current.red() * cur_a / 255.0
                cur_g = current.green() * cur_a / 255.0
                cur_b = current.blue() * cur_a / 255.0
                result_r = cur_r + (avg_r - cur_r) * blend
                result_g = cur_g + (avg_g - cur_g) * blend
                result_b = cur_b + (avg_b - cur_b) * blend
                new_color = QColor(
                    round(result_r * 255.0 / result_a),
                    round(result_g * 255.0 / result_a),
                    round(result_b * 255.0 / result_a),
                    round(result_a),
                )
            if image.pixelColor(tx, ty) != new_color:
                layers.paint_pixel(tx, ty, new_color)
        self._painted_cell = cell

    def _paint_cell_fill(self, cell: tuple[int, int]) -> None:
        """Fill: flood-fill ``cell``'s equal-color area with the stroke's colors.

        The region — all 4-connected cells of exactly the clicked color on
        the active layer, see :func:`_flood_fill_cells` — is collected
        before anything is painted. Each region cell then takes its color
        from the stroke's pattern (roles anchored at the image origin), so
        "keep background" and the right-button swap apply per cell, and
        mirror modes paint every copy. Pixels already holding the new color
        are skipped: ``paint_pixel`` marks an edit dirty unconditionally,
        and without this a click on an already-filled area would add an
        empty undo step. With an active selection the fill applies inside
        it only: clicks outside do nothing, and region cells (and mirror
        copies) beyond the border are refused by ``paint_pixel`` — the flood
        may cross the border, but no pixel there is written.
        """
        layers = self._layers
        if layers.selection is not None and cell not in layers.selection:
            return  # clicks outside the selection fill nothing
        image = layers.layer(layers.active_index).image

        def color_at(target: tuple[int, int]) -> QColor:
            return image.pixelColor(*target)

        region = _flood_fill_cells(layers.width, layers.height, cell, color_at)
        for source in region:
            color = self._stroke_color(source)
            if color is None:
                continue  # keep background skips this cell
            for target in self._mirrored_cells(
                source, mode=self._stroke_mirror_mode
            ):
                current = layers.layer(layers.active_index).image.pixelColor(
                    *target
                )
                if current != color:
                    self._layers.paint_pixel(*target, color)
        # Track the stroke position even when every pixel was skipped.
        self._painted_cell = cell

    def _fit_block_size(self) -> int:
        """Largest integer block size that lets image and axis numbers fit.

        The gutter kept around the image grows with the block size, since
        the axis numbers are as big as one block. While the plain
        :data:`CANVAS_MARGIN` still covers the labels, blocks are limited
        by ``block * cells + 2 * CANVAS_MARGIN``; once they do not fit,
        the gutter becomes ``block + LABEL_GAP`` and the constraint turns
        into ``block * (cells + 2) + 2 * LABEL_GAP``.
        """
        assert self._layers.is_ready

        def fit(span: int, cells: int) -> int:
            x = max(1, span - 2 * CANVAS_MARGIN) // cells
            if x + LABEL_GAP <= CANVAS_MARGIN:
                return x
            return max(1, (span - 2 * LABEL_GAP) // (cells + 2))

        x = min(
            fit(self.width(), self._layers.width),
            fit(self.height(), self._layers.height),
        )
        return max(BLOCK_SIZE_MIN, min(BLOCK_SIZE_MAX, x))

    def _update_block_size(self) -> None:
        """Re-run the auto-fit calculation if we are not zooming manually."""
        if self._auto_fit and self._layers.is_ready:
            self._block_size = self._fit_block_size()

    def _image_rect(self) -> QRect:
        """The widget-space rectangle the image is drawn into.

        Centered, then shifted by the hand tool's view offset — every
        coordinate mapping and overlay derives from this one rect, so a
        pan moves cells, previews and selection marks all alike. The
        offset is clamped here (see :meth:`_view_offset_clamped`) so the
        image can never be dragged fully out of view, even after a window
        resize or zoom change made the stored value stale.
        """
        assert self._layers.is_ready
        w = self._layers.width * self._block_size
        h = self._layers.height * self._block_size
        offset = self._view_offset_clamped()
        x = (self.width() - w) // 2 + offset.x()
        y = (self.height() - h) // 2 + offset.y()
        return QRect(x, y, w, h)

    def _view_offset_clamped(self) -> QPoint:
        """The stored view offset clamped per axis so at least
        :data:`HAND_MARGIN` screen pixels of the image stay on screen.
        """
        assert self._layers.is_ready
        w = self._layers.width * self._block_size
        h = self._layers.height * self._block_size

        def clamp(center: int, extent: int, span: int, off: int) -> int:
            # Visible requires center + off < span - margin (left/top edge
            # not past it) and center + off + extent > margin (right/bottom
            # edge still in); an image smaller than the margin band just
            # stays centered.
            lo = HAND_MARGIN - center - extent + 1
            hi = span - HAND_MARGIN - center - 1
            if lo > hi:
                return 0
            return max(lo, min(hi, off))

        cx = (self.width() - w) // 2
        cy = (self.height() - h) // 2
        return QPoint(
            clamp(cx, w, self.width(), self._view_offset.x()),
            clamp(cy, h, self.height(), self._view_offset.y()),
        )

    def _update_cursor(self) -> None:
        """Hand cursors: closed while dragging, open while hovering with
        the tool selected; the move tool gets the four-arrow sizing
        cursor; every other tool keeps the default arrow."""
        if self._pan_anchor is not None:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._tool == DrawTool.HAND:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif self._tool == DrawTool.MOVE:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.unsetCursor()

    def _cell_at(self, pos: QPoint) -> tuple[int, int] | None:
        """The image cell under widget position ``pos``, or ``None``."""
        if not self._layers.is_ready:
            return None
        rect = self._image_rect()
        col = (pos.x() - rect.x()) // self._block_size
        row = (pos.y() - rect.y()) // self._block_size
        if 0 <= col < self._layers.width and 0 <= row < self._layers.height:
            return (col, row)
        return None

    def _cell_screen_rect(self, cell: tuple[int, int], margin: int = 0) -> QRect:
        """The widget-space rectangle of ``cell``, grown by ``margin``."""
        col, row = cell
        rect = self._image_rect()
        x = rect.x() + col * self._block_size
        y = rect.y() + row * self._block_size
        return QRect(x, y, self._block_size, self._block_size).adjusted(
            -margin, -margin, margin, margin
        )

    def _draw_grid_frames(
        self, painter: QPainter, target: QRect, composite: QImage
    ) -> None:
        """Frame every painted (non-transparent) block with a 1 px black line.

        The frame is aligned to the grid boundary lines (``x … x + block``,
        clamped at the image edge), so it restores the cell lines a painted
        block covered and never draws beside them doubled or misaligned.
        """
        painter.setPen(_grid_pen())
        stride = composite.bytesPerLine()
        bits = composite.constBits()  # raw ARGB32 bytes; alpha is byte 3 (BGRA)
        bs = self._block_size
        for row in range(composite.height()):
            base = row * stride
            for col in range(composite.width()):
                if bits[base + 4 * col + 3]:
                    x = target.x() + col * bs
                    y = target.y() + row * bs
                    # drawRect renders its right/bottom edges at
                    # (x + width, y + height), so a bs-by-bs rect outlines
                    # exactly the cell's boundary lines; the min() clamps
                    # blocks at the image edge to stay inside it.
                    painter.drawRect(
                        x,
                        y,
                        min(bs, target.right() - x),
                        min(bs, target.bottom() - y),
                    )

    def _draw_axis_numbers(self, painter: QPainter, target: QRect) -> None:
        """Number every :data:`LABEL_STEP`-th column above and row left of
        the image, starting with 1 at the top-left corner (positions 1, 5,
        10, 15 ...).

        The font size follows the block size, so the numbers grow and
        shrink while zooming. Each label is placed by its *baseline* via
        :meth:`QPainter.drawText` with a point: the rectangle overload
        clips the text to that rectangle, which would cut off the top of
        digits whenever their box rises above the layout rect. Multi-digit
        labels are wider than one block and extend into the surrounding
        gutter; they get clipped by the widget edge only when zoomed in
        near it.
        """
        font = self.font()
        font.setPixelSize(self._block_size)
        painter.setFont(font)
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        metrics = QFontMetrics(font)
        cap = metrics.capHeight()
        bs = self._block_size

        def labeled(number: int) -> bool:
            return number == 1 or number % LABEL_STEP == 0

        # Column numbers, horizontally centered over their column with the
        # baseline (the digits' bottom edge, they have no descenders)
        # LABEL_GAP px above the image's top edge.
        for col in range(self._layers.width):
            if not labeled(col + 1):
                continue
            text = str(col + 1)
            x = target.x() + (col + 0.5) * bs - metrics.horizontalAdvance(text) / 2
            painter.drawText(QPointF(x, target.y() - LABEL_GAP), text)

        # Row numbers, right-aligned in the gutter and vertically centered
        # on their row: baseline half a cap height below the row center.
        for row in range(self._layers.height):
            if not labeled(row + 1):
                continue
            text = str(row + 1)
            x = target.x() - LABEL_GAP - metrics.horizontalAdvance(text)
            y = target.y() + row * bs + bs / 2 + cap / 2
            painter.drawText(QPointF(x, y), text)

    # --- Qt event handlers --------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_block_size()
        self.update()

    def wheelEvent(self, event) -> None:
        """Zoom in/out by changing the block size with the mouse wheel.

        Each full wheel notch (120 angle units) changes the block size by
        exactly one pixel for smooth, predictable zooming. Sub-notch deltas
        from high-resolution wheels and touchpads are accumulated so they
        do not trigger multiple steps per gesture.
        """
        if not self._layers.is_ready:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return

        self._wheel_accum += delta
        steps = 0
        while abs(self._wheel_accum) >= 120:
            direction = 1 if self._wheel_accum > 0 else -1
            self._wheel_accum -= 120 * direction
            steps += direction
        if steps:
            self.set_block_size(self._block_size + steps)
            # Don't store up slack at the limits (would cause a jump back).
            if self._block_size in (BLOCK_SIZE_MIN, BLOCK_SIZE_MAX):
                self._wheel_accum = 0

    def _shape_endpoint(self) -> tuple[int, int] | None:
        """The effective preview endpoint, Shift-snapped for line/oval/gradient."""
        if self._shape_start is None or self._shape_raw_end is None:
            return None
        if self._shape_shift and self._stroke_tool in (
            DrawTool.LINE,
            DrawTool.OVAL,
            DrawTool.GRADIENT,
            DrawTool.RADIAL_GRADIENT,
        ):
            snap = (
                _snap_circle_endpoint
                if self._stroke_tool in (DrawTool.OVAL, DrawTool.RADIAL_GRADIENT)
                else _snap_line_endpoint
            )
            return snap(self._shape_start, self._shape_raw_end)
        return self._shape_raw_end

    def _preview_region(
        self, start: tuple[int, int], end: tuple[int, int]
    ) -> QRect:
        """The widget area covered by the line preview incl. its mirrors."""
        region = QRect()
        for step in _line_cells(start, end):
            for mirror in self._mirrored_cells(
                step, mode=self._stroke_mirror_mode
            ):
                region = region.united(self._cell_screen_rect(mirror))
        return region

    def _finish_shape_preview(self) -> None:
        """Drop the rubber band and repaint the area it covered."""
        if self._shape_start is not None:
            end = self._shape_endpoint()
            wide = self._stroke_tool in (
                DrawTool.RECTANGLE,
                DrawTool.OVAL,
                DrawTool.GRADIENT,
                DrawTool.RADIAL_GRADIENT,
            )
            region = QRect()
            if end is not None and not wide:
                region = self._preview_region(self._shape_start, end)
            self._shape_start = None
            self._shape_raw_end = None
            if wide:  # rotated outlines can span a wide area
                self.update()
            elif not region.isNull():
                self.update(region)

    def _commit_line(self) -> None:
        """Paint the previewed line (mirrors, pattern, keep-background)."""
        start = self._shape_start
        end = self._shape_endpoint()
        if start is None or end is None:
            return
        for step in _line_cells(start, end):
            if not self._in_image(step):
                continue  # Shift-snapping may push the endpoint outside
            color = self._stroke_color(step)
            if color is None:
                continue
            for mirror in self._mirrored_cells(
                step, mode=self._stroke_mirror_mode
            ):
                self._layers.paint_pixel(*mirror, color)

    def _commit_rectangle(self) -> None:
        """Paint the previewed rectangle (mirrors, pattern, keep-background)."""
        end = self._shape_endpoint()
        if self._shape_start is None or end is None:
            return
        for cell in _rectangle_cells(
            self._shape_start,
            end,
            self._rect_rounding,
            self._rect_angle,
            self._rect_filled,
        ):
            if not self._in_image(cell):
                continue  # rotation can carry corners outside the image
            color = self._stroke_color(cell)
            if color is None:
                continue
            for mirror in self._mirrored_cells(
                cell, mode=self._stroke_mirror_mode
            ):
                self._layers.paint_pixel(*mirror, color)

    def _commit_oval(self) -> None:
        """Paint the previewed oval (mirrors, pattern, keep-background)."""
        end = self._shape_endpoint()
        if self._shape_start is None or end is None:
            return
        for cell in _ellipse_cells(
            self._shape_start,
            end,
            self._oval_angle,
            self._oval_filled,
        ):
            if not self._in_image(cell):
                continue  # rotation and Shift-snapping can leave the image
            color = self._stroke_color(cell)
            if color is None:
                continue
            for mirror in self._mirrored_cells(
                cell, mode=self._stroke_mirror_mode
            ):
                self._layers.paint_pixel(*mirror, color)

    def _commit_gradient(self) -> None:
        """Paint the previewed gradient (mirrors, keep-background).

        Every image cell gets its ramp value from :func:`_gradient_cells`
        and its color from :meth:`_gradient_color`, so the committed pixels
        are exactly what the live preview showed. Mirror modes paint each
        mirrored copy in its source cell's color like all other tools.
        """
        end = self._shape_endpoint()
        if self._shape_start is None or end is None:
            return
        for cell, t in _gradient_cells(
            self._layers.width, self._layers.height, self._shape_start, end
        ):
            color = self._gradient_color(cell, t, self._gradient_patterned)
            if color is None:
                continue
            for mirror in self._mirrored_cells(
                cell, mode=self._stroke_mirror_mode
            ):
                self._layers.paint_pixel(*mirror, color)

    def _commit_radial_gradient(self) -> None:
        """Paint the previewed radial gradient (mirrors, keep-background).

        The cells inside the dragged ellipse get their ramp values from
        :func:`_radial_gradient_cells` and their colors from
        :meth:`_gradient_color`, so the committed pixels are exactly what
        the live preview showed. Like the oval tool nothing outside the
        ellipse is touched; mirror modes paint each mirrored copy in its
        source cell's color as everywhere else.
        """
        end = self._shape_endpoint()
        if self._shape_start is None or end is None:
            return
        for cell, t in _radial_gradient_cells(
            self._shape_start, end, self._radial_angle
        ):
            if not self._in_image(cell):
                continue  # rotation and Shift-snapping can leave the image
            color = self._gradient_color(cell, t, self._radial_patterned)
            if color is None:
                continue
            for mirror in self._mirrored_cells(
                cell, mode=self._stroke_mirror_mode
            ):
                self._layers.paint_pixel(*mirror, color)

    def mousePressEvent(self, event) -> None:
        """Start a pencil/eraser stroke or a shape rubber band."""
        cell = self._cell_at(event.position().toPoint())
        if cell is None:
            return
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            if self._paste_active:
                # A waiting paste claims the click regardless of tool:
                # left button places it here, right button cancels it.
                if event.button() == Qt.MouseButton.LeftButton:
                    self._commit_paste(cell)
                else:
                    self._paste_active = False
                    self.update()
                return
            if self._tool in (DrawTool.RECT_SELECT, DrawTool.OVAL_SELECT):
                # Selecting touches no pixels: no undo transaction and no
                # stroke state; left drags a rubber band (rectangle or oval
                # shape, kept stable via _sel_tool), right deselects.
                if self._sel_start is None:
                    if event.button() == Qt.MouseButton.LeftButton:
                        self._sel_start = cell
                        self._sel_raw_end = cell
                        self._sel_tool = self._tool
                        self._sel_shift = bool(
                            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                        )
                        self.update()  # zero-size preview at the press cell
                    else:
                        self.clear_selection()
                return
            if self._tool == DrawTool.COLOR_SELECT:
                # Like the rectangle selection this changes no pixels: no
                # undo transaction, no stroke state, and an already active
                # selection does not constrain the click — it is about to
                # change. Left selects the clicked color's connected area,
                # Shift adds such an area to the current selection and Alt
                # subtracts one from it; right deselects everything.
                if event.button() == Qt.MouseButton.LeftButton:
                    modifiers = event.modifiers()
                    self._wand_preview_subtract = bool(
                        modifiers & Qt.KeyboardModifier.AltModifier
                    )
                    region = self._wand_region(cell)
                    current = self._layers.selection
                    if self._wand_preview_subtract and current is not None:
                        self._layers.set_selection(current - region)
                    elif (
                        modifiers & Qt.KeyboardModifier.ShiftModifier
                        and current is not None
                    ):
                        self._layers.set_selection(current | region)
                    else:
                        self._layers.set_selection(region)
                    # The area under the cursor is committed now; drop its
                    # preview until the pointer moves on or a strength key
                    # asks to see it again.
                    self._wand_preview = None
                    self.update()
                else:
                    self.clear_selection()
                return
            if self._tool == DrawTool.COLOR_REPLACE:
                # One-shot layer-wide color swap on press; dragging adds
                # nothing (the sampled color is gone after the first
                # click), so there is no stroke state. Left button swaps
                # to the foreground color, right button to the background.
                if event.button() in (
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.RightButton,
                ):
                    self._commit_color_replace(
                        cell, event.button() == Qt.MouseButton.RightButton
                    )
                return
            if self._tool == DrawTool.COLOR_PICK:
                # The eyedropper changes no pixels and no selection: it
                # just reads the composited color under the cursor and
                # hands it to the palette (left button → foreground,
                # right button → background, like every other tool's
                # button convention). The tool stays active for further
                # picks.
                is_background = event.button() == Qt.MouseButton.RightButton
                if (
                    is_background
                    or event.button() == Qt.MouseButton.LeftButton
                ):
                    self.color_picked.emit(self.view_color(cell), is_background)
                return
            if self._tool == DrawTool.MOVE:
                # Moving manipulates existing pixels instead of painting
                # new ones: the left button grabs the movable content and
                # drags it (see :meth:`_begin_move_drag`), committing on
                # release; no undo transaction or stroke state starts
                # here. The right button keeps its deselect role.
                if event.button() == Qt.MouseButton.LeftButton:
                    self._begin_move_drag(event.position().toPoint())
                else:
                    self.clear_selection()
                return
            if self._tool == DrawTool.HAND:
                # Panning touches nothing: remember where the drag started
                # in widget space and move the view offset from there.
                self._pan_anchor = event.position().toPoint()
                self._pan_start_offset = QPoint(self._view_offset)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                return
            self._paint_button = event.button()
            # The stroke keeps its tool, symmetry, pattern and keep-background.
            self._stroke_tool = self._tool
            self._stroke_mirror_mode = self._mirror_mode
            self._stroke_pattern = self._pattern
            self._stroke_keep_background = self._keep_background
            self._stroke_erase_size = self._erase_size
            self._stroke_eraser_shape = self._eraser_shape
            self._stroke_brush_size = self._brush_size
            self._stroke_brush_shape = self._brush_shape
            self._stroke_spray_size = self._spray_size
            self._stroke_spray_shape = self._spray_shape
            self._stroke_spray_density = self._spray_density
            self._stroke_blur_size = self._blur_size
            self._stroke_blur_shape = self._blur_shape
            self._stroke_blur_strength = self._blur_strength
            # One undo step per stroke; nested paint_pixel calls join it.
            self._layers.begin_edit()
            if self._stroke_tool in (
                DrawTool.LINE,
                DrawTool.RECTANGLE,
                DrawTool.OVAL,
                DrawTool.GRADIENT,
                DrawTool.RADIAL_GRADIENT,
            ):
                self._shape_start = cell
                self._shape_raw_end = cell
                self._shape_shift = bool(
                    event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                )
                self.update(self._cell_screen_rect(cell))  # zero-size preview
            else:
                self._paint_cell(cell)

    def mouseReleaseEvent(self, event) -> None:
        """Stop painting; the shape tools commit their preview first."""
        if self._pan_anchor is not None and event.button() in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.RightButton,
        ):
            self._pan_anchor = None
            self._update_cursor()
            return
        if self._sel_start is not None and event.button() == Qt.MouseButton.LeftButton:
            self._commit_selection_drag()
            return
        if self._move_press_pos is not None and event.button() == Qt.MouseButton.LeftButton:
            # The move drag commits its previewed shift as one undo step.
            self._finish_move_drag(commit=True)
            return
        if event.button() == self._paint_button:
            if self._shape_start is not None:
                if self._stroke_tool == DrawTool.LINE:
                    self._shape_shift = bool(
                        event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    )
                    self._commit_line()
                elif self._stroke_tool == DrawTool.RECTANGLE:
                    self._commit_rectangle()
                    # Every new rectangle starts fresh again.
                    self._reset_rectangle_settings()
                elif self._stroke_tool == DrawTool.OVAL:
                    self._shape_shift = bool(
                        event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    )
                    self._commit_oval()
                    # Every new oval starts fresh again.
                    self._reset_oval_settings()
                elif self._stroke_tool == DrawTool.GRADIENT:
                    self._shape_shift = bool(
                        event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    )
                    self._commit_gradient()
                    # Every new gradient starts fresh again.
                    self._reset_gradient_settings()
                elif self._stroke_tool == DrawTool.RADIAL_GRADIENT:
                    self._shape_shift = bool(
                        event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    )
                    self._commit_radial_gradient()
                    # Every new radial gradient starts fresh again.
                    self._reset_radial_settings()
            self._finish_shape_preview()
            self._layers.end_edit()
            self._paint_button = None
            self._painted_cell = None

    def _hover_repaint(self, cell: tuple[int, int] | None) -> None:
        """Mark the hover outlines of ``cell`` and its mirrors dirty."""
        if cell is None:
            return
        for mirrored in self._hover_footprint(cell):
            self.update(self._cell_screen_rect(mirrored, margin=4))

    def mouseMoveEvent(self, event) -> None:
        """Track the pointer; paint strokes / update shape-tool previews."""
        pos = event.position().toPoint()
        if self._pan_anchor is not None:
            # A running hand drag just shifts the view offset by the
            # pointer's delta from where it went down; all cell mappings
            # follow through _image_rect.
            self._view_offset = QPoint(
                self._pan_start_offset.x() + pos.x() - self._pan_anchor.x(),
                self._pan_start_offset.y() + pos.y() - self._pan_anchor.y(),
            )
            self.update()
        # The wand preview tints differently while Alt signals subtraction;
        # track the modifier even without a cell change.
        subtract = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        alt_changed = subtract != self._wand_preview_subtract
        self._wand_preview_subtract = subtract
        if self._sel_start is not None:
            cell = self._cell_at(pos)
            if cell is not None:  # outside keeps the previous endpoint
                old_end = self._sel_endpoint()
                self._sel_raw_end = cell
                self._sel_shift = bool(
                    event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                )
                if old_end != self._sel_endpoint():
                    self.update()  # rotated outline hard to bound
        elif self._move_press_pos is not None:
            # A running move drag tracks the pointer even beyond the
            # image bounds — content may hang over an edge while dragging.
            old_offset = self._move_offset
            self._move_shift = bool(
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            )
            self._move_offset = self._move_offset_for(pos)
            if self._move_offset != old_offset:
                self._move_preview = self._move_preview_layer()
                self.update()
        elif self._paint_button is not None:
            cell = self._cell_at(pos)
            if self._stroke_tool in (
                DrawTool.LINE,
                DrawTool.RECTANGLE,
                DrawTool.OVAL,
                DrawTool.GRADIENT,
                DrawTool.RADIAL_GRADIENT,
            ):
                if cell is not None:  # outside keeps the previous endpoint
                    old_end = self._shape_endpoint()
                    self._shape_raw_end = cell
                    self._shape_shift = bool(
                        event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    )
                    new_end = self._shape_endpoint()
                    if (
                        old_end is not None
                        and new_end is not None
                        and old_end != new_end
                    ):
                        if self._stroke_tool == DrawTool.LINE:
                            region = self._preview_region(
                                self._shape_start, old_end
                            ).united(
                                self._preview_region(self._shape_start, new_end)
                            )
                            if not region.isNull():
                                self.update(region)
                        else:  # rectangle/oval/gradient: extent hard to bound
                            self.update()
            elif cell is not None and cell != self._painted_cell:
                self._paint_cell(cell)

        cell = self._cell_at(pos)
        if cell != self._hover_cell:
            for stale in (self._hover_cell, cell):  # repaint old and new
                self._hover_repaint(stale)
            self._hover_cell = cell
            self.hover_changed.emit(cell)
            if self._paste_active:
                self.update()  # the paste preview follows the pointer
            if self._tool == DrawTool.COLOR_SELECT:
                self._update_wand_preview()
        elif alt_changed and self._wand_preview is not None:
            self.update()  # re-tint the preview for add/subtract mode

    def leaveEvent(self, event) -> None:
        """Drop the hover outline when the pointer leaves the canvas."""
        if self._hover_cell is not None:
            self._hover_repaint(self._hover_cell)
            self._hover_cell = None
            self.hover_changed.emit(None)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Window))
        if not self._layers.is_ready:
            return

        target = self._image_rect()

        # Gray background marks the empty canvas; transparent layer pixels
        # show it, painted ones cover their cell. With the grid view on,
        # black 1 px lines mark every cell and later frame painted blocks.
        painter.fillRect(target, CANVAS_GRAY)
        show_grid = self._grid_visible and self._block_size >= MIN_GRID_BLOCK
        if show_grid:
            painter.setPen(_grid_pen())
            x0, y0 = target.x(), target.y()
            for gx in range(x0 + self._block_size, target.right(), self._block_size):
                painter.drawLine(gx, y0, gx, target.bottom())
            for gy in range(y0 + self._block_size, target.bottom(), self._block_size):
                painter.drawLine(x0, gy, target.right(), gy)

        # While a move drag runs, the active layer composites through its
        # preview copy: grabbed content at the current offset, sources
        # already vacated — what releasing will show.
        composite = self._composited(active_override=self._move_preview)

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(target, composite)

        # Shape tool rubber band (line, rectangle, oval, gradient): previewed
        # cells in their exact final colors (pattern, keep-background and
        # mirrors included) plus the grid frame painted cells get, so
        # releasing changes nothing. With an active selection, cells outside
        # it are left out of the preview as well — exactly what committing
        # through ``paint_pixel`` will paint.
        if self._shape_start is not None and self._paint_button is not None:
            end = self._shape_endpoint()
            selection = self._layers.selection
            if end is not None:
                bs = self._block_size
                if show_grid:
                    painter.setPen(_grid_pen())
                ramp: dict[tuple[int, int], float] | None = None
                patterned = self._gradient_patterned
                if self._stroke_tool == DrawTool.RECTANGLE:
                    steps = _rectangle_cells(
                        self._shape_start,
                        end,
                        self._rect_rounding,
                        self._rect_angle,
                        self._rect_filled,
                    )
                elif self._stroke_tool == DrawTool.OVAL:
                    steps = _ellipse_cells(
                        self._shape_start,
                        end,
                        self._oval_angle,
                        self._oval_filled,
                    )
                elif self._stroke_tool == DrawTool.GRADIENT:
                    pairs = _gradient_cells(
                        self._layers.width,
                        self._layers.height,
                        self._shape_start,
                        end,
                    )
                    steps = [cell for cell, _ in pairs]
                    ramp = dict(pairs)
                elif self._stroke_tool == DrawTool.RADIAL_GRADIENT:
                    pairs = _radial_gradient_cells(
                        self._shape_start, end, self._radial_angle
                    )
                    steps = [cell for cell, _ in pairs]
                    ramp = dict(pairs)
                    patterned = self._radial_patterned
                else:
                    steps = _line_cells(self._shape_start, end)
                for step in steps:
                    if not self._in_image(step):
                        continue  # snapped outside
                    if ramp is None:
                        color = self._stroke_color(step)
                    else:
                        color = self._gradient_color(step, ramp[step], patterned)
                    if color is None:
                        continue
                    for mirror in self._mirrored_cells(
                        step, mode=self._stroke_mirror_mode
                    ):
                        if selection is not None and mirror not in selection:
                            continue  # paint_pixel would refuse it on commit
                        rect = self._cell_screen_rect(mirror)
                        painter.fillRect(rect, color)
                        if show_grid:
                            # Same frame as _draw_grid_frames paints for
                            # committed cells (aligned to grid borders).
                            painter.drawRect(
                                rect.x(),
                                rect.y(),
                                min(bs, target.right() - rect.x()),
                                min(bs, target.bottom() - rect.y()),
                            )

        if show_grid:
            self._draw_grid_frames(painter, target, composite)
            self._draw_axis_numbers(painter, target)

        # Wand hover preview: the exact area the next click would select,
        # tinted translucently (reddish while Alt signals a subtracting
        # click) and rimmed with the same stipple a committed selection gets.
        if self._wand_preview:
            preview = sorted(self._wand_preview)
            tint = (
                WAND_PREVIEW_SUBTRACT
                if self._wand_preview_subtract
                else WAND_PREVIEW_ADD
            )
            for preview_cell in preview:
                painter.fillRect(self._cell_screen_rect(preview_cell), tint)
            self._draw_selection_stipple(painter, _rim(preview))

        # Selection markers: while dragging a new one its live outline is
        # traced (rotating with `,` / `.`), otherwise the committed border
        # stays stippled across every tool. A waiting paste preview is
        # painted on top, translucent and already clipped like committing
        # it would be — to the image bounds and to an active selection.
        if self._sel_start is not None:
            cells = self._selection_drag_cells()
            self._draw_selection_stipple(painter, _rim(sorted(cells)))
        elif self._selection_border:
            self._draw_selection_stipple(painter, self._selection_border)

        if (
            self._paste_active
            and self._clipboard is not None
            and self._hover_cell is not None
        ):
            content = self._clipboard
            selection = self._layers.selection
            origin = self._paste_origin(self._hover_cell)
            for lx, ly in content.cells:
                target_cell = (origin[0] + lx, origin[1] + ly)
                if not self._in_image(target_cell):
                    continue
                if selection is not None and target_cell not in selection:
                    continue
                color = QColor(content.image.pixelColor(lx, ly))
                if color.alpha() == 0:
                    continue
                color.setAlpha(PASTE_PREVIEW_ALPHA)
                painter.fillRect(self._cell_screen_rect(target_cell), color)

        painter.setPen(QPen(GRID_DARK))
        painter.drawRect(target.adjusted(0, 0, -1, -1))

        # Krita-style hover outline: black ring 2 px outside the cell,
        # white ring directly at its border. The inner adjustment undoes
        # QPainter's inclusive right/bottom edge so rings stay symmetric.
        # With mirroring active, every cell that a stroke would hit gets
        # one, previewing the whole symmetric result; the erase tool adds
        # its area cells, previewing the shape and size it will cut out.
        if self._hover_cell is not None:
            for mirrored in self._hover_footprint(self._hover_cell):
                cell = self._cell_screen_rect(mirrored)
                painter.setPen(QPen(HOVER_OUTER))
                painter.drawRect(cell.adjusted(-2, -2, 1, 1))
                painter.setPen(QPen(HOVER_INNER))
                painter.drawRect(cell.adjusted(-1, -1, 0, 0))
