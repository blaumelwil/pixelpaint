"""The fixed color palette shown on the right side of the window."""

from __future__ import annotations

from PySide6.QtGui import QColor

#: Number of hue columns in the palette grid.
HUE_COLUMNS = 16

#: Hue of each color column in degrees (ordered left to right).
#: Evenly spaced 22.5 deg steps, except around yellow: an extra warm
#: yellow column at 55 deg replaces one green column (90 deg), so the
#: yellow tones get less greenish.
HUES_DEGREES: tuple[float, ...] = (
    0.0,    # red
    22.5,   # orange-red
    45.0,   # amber
    55.0,   # warm yellow (less greenish than 67.5)
    67.5,   # yellow
    97.5,   # yellow-green
    135.0,  # medium green
    157.5,  # spring green
    180.0,  # cyan
    202.5,  # light blue
    225.0,  # blue
    247.5,  # blue-violet
    270.0,  # violet
    292.5,  # purple
    315.0,  # magenta
    337.5,  # pink
)


def _build_palette() -> list[QColor]:
    """Build the fixed palette: 7 colored rows + a grayscale ramp row.

    The colored rows are ordered by brightness: dark at the top, getting
    brighter in even steps down to bright pastels directly above the
    grayscale ramp. Row lightness is defined in HSL, whose lightness axis
    matches perceived brightness far better than HSV's value.
    """
    colors: list[QColor] = []

    # Seven evenly spaced HSL lightness levels from dark to near-white,
    # each rendered with the 16 palette hues at full saturation.
    for lightness in (0.15, 0.28, 0.41, 0.54, 0.67, 0.80, 0.93):
        for hue in HUES_DEGREES:
            colors.append(QColor.fromHslF(hue / 360.0, 1.0, lightness))

    # Grayscale ramp from black to white.
    for i in range(HUE_COLUMNS):
        g = round(255 * i / (HUE_COLUMNS - 1))
        colors.append(QColor(g, g, g))

    return colors


#: The fixed palette: exactly 128 colors, ordered row by row (16 per row).
PALETTE_COLORS: list[QColor] = _build_palette()
