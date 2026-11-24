"""Toolbar icons loaded from PNG assets.

Every drawing tool, mirror mode and layer-rotation or mirror command has
a white pixel-art icon (64×64, transparent background) in
``pixelpaint/assets/icons``. The public entry points used by the main
window's toolbar are :func:`make_tool_icon`, :func:`make_mirror_icon`,
:func:`make_rotate_icon` and :func:`make_flip_icon`: they load the asset
for the requested
tool or mode, scale it to the toolbar's icon size at the display's
device pixel ratio with nearest-neighbor sampling (keeping the pixel art
crisp) and tint the shape with the caller's color — so light and dark
themes each get icons in the palette's button-text tone while all icons
share one size and style. The two gradient-tool icons are the exception:
their assets carry a baked-in black → white ramp which is kept as-is and
only ringed with a tint-colored outline. Rendered results are cached per
asset and color.

The source material lives in ``NewIcons/`` next to the project root; its
``Tools.csv`` is a design reference only — shortcuts are defined in
:mod:`pixelpaint.tools`.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QGuiApplication, QPixmap

from pixelpaint.canvas import MirrorMode
from pixelpaint.tools import DrawTool

#: Directory of the PNG icon assets inside the package.
_ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"

#: Logical edge length of every toolbar icon (device pixels are scaled by
#: the display's pixel ratio on top of this).
ICON_SIZE = 16

#: Asset file name (without extension) per drawing tool, keyed by the tool.
_TOOL_ASSETS: dict[DrawTool, str] = {
    DrawTool.PENCIL: "pencil",
    DrawTool.BRUSH: "brush",
    DrawTool.SPRAY: "spray",
    DrawTool.LINE: "line",
    DrawTool.ERASER: "eraser",
    DrawTool.BLUR: "blur",
    DrawTool.RECTANGLE: "rect",
    DrawTool.OVAL: "ellipse",
    DrawTool.FILL: "fill",
    DrawTool.GRADIENT: "gradient",
    DrawTool.RADIAL_GRADIENT: "gradient_radial",
    DrawTool.RECT_SELECT: "select",
    DrawTool.OVAL_SELECT: "circle_select",
    DrawTool.COLOR_SELECT: "wand",
    DrawTool.COLOR_REPLACE: "color_replace",
    DrawTool.COLOR_PICK: "picker",
    DrawTool.MOVE: "move",
    DrawTool.HAND: "hand",
}

#: Asset file name per mirror mode, keyed by the mode.
_MIRROR_ASSETS: dict[MirrorMode, str] = {
    MirrorMode.NONE: "mirror_none",
    MirrorMode.HORIZONTAL: "mirror_horizontal",
    MirrorMode.VERTICAL: "mirror_vertical",
    MirrorMode.BOTH: "mirror_both",
    MirrorMode.DIAGONAL_45: "mirror_diagonal",
}

#: Assets that keep their own baked-in colors (the gradient tools' black →
#: white ramps). Instead of a flat tint fill these get a one-pixel outline
#: in the theme color, so both ends of the ramp stay visible on any theme.
_COLORFUL_ASSETS = frozenset({"gradient", "gradient_radial"})

#: Finished icons keyed by ``(asset name, color)``, so each combination is
#: loaded and tinted at most once.
_cache: dict[tuple[str, str], QIcon] = {}


def _load_tinted(name: str, color: QColor) -> QIcon:
    """The named asset scaled to toolbar size and adapted to ``color``.

    The white source PNG defines the shape only: after scaling, a
    ``SourceIn`` fill replaces every opaque pixel's color while keeping
    its alpha, so one asset serves any theme. Assets in
    :data:`_COLORFUL_ASSETS` instead keep their baked-in gray ramp and
    gain a one-pixel ring of ``color`` around the silhouette. Raises
    ``FileNotFoundError`` naming the missing asset rather than showing
    blank buttons.
    """
    key = (name, color.name(QColor.NameFormat.HexArgb))
    icon = _cache.get(key)
    if icon is not None:
        return icon

    path = _ICON_DIR / f"{name}.png"
    image = QImage(str(path))
    if image.isNull():
        raise FileNotFoundError(f"Missing toolbar icon asset: {path}")

    app = QGuiApplication.instance()
    ratio = float(app.devicePixelRatio()) if app is not None else 1.0
    size = max(1, round(ICON_SIZE * ratio))
    source = image.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.drawImage(0, 0, source)
    if name in _COLORFUL_ASSETS:
        # Keep the ramp; ring the silhouette with the theme color so the
        # black end reads on dark themes and the white end on light ones.
        outline = QImage(size, size, QImage.Format_ARGB32)
        outline.fill(Qt.GlobalColor.transparent)
        for y in range(size):
            for x in range(size):
                if source.pixelColor(x, y).alpha() > 0:
                    continue  # inside the shape: the ramp shows through
                if any(
                    0 <= x + dx < size and 0 <= y + dy < size
                    and source.pixelColor(x + dx, y + dy).alpha() > 0
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                ):
                    outline.setPixelColor(x, y, color)
        painter.drawImage(0, 0, outline)
    else:
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), color)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)

    icon = QIcon(pixmap)
    _cache[key] = icon
    return icon


def make_tool_icon(tool: DrawTool, color: QColor) -> QIcon:
    """The toolbar icon of drawing tool ``tool`` in the given tint."""
    return _load_tinted(_TOOL_ASSETS[tool], color)


def make_mirror_icon(mode: MirrorMode, color: QColor) -> QIcon:
    """The toolbar icon of mirror mode ``mode`` in the given tint."""
    return _load_tinted(_MIRROR_ASSETS[mode], color)


def make_rotate_icon(clockwise: bool, color: QColor) -> QIcon:
    """The toolbar icon of a 90° layer rotation in the given tint.

    The clockwise asset mirrored is the counterclockwise one, so both
    buttons share exactly the same circular-arrow shape.
    """
    return _load_tinted("rotate_cw" if clockwise else "rotate_ccw", color)


def make_flip_icon(horizontal: bool, color: QColor) -> QIcon:
    """The toolbar icon of a layer mirror in the given tint.

    ``horizontal`` mirrors left↔right (vertical axis line), otherwise
    top↔bottom; the vertical asset is the horizontal one transposed.
    """
    return _load_tinted("flip_h" if horizontal else "flip_v", color)
