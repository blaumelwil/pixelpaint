"""Paint pattern tiles that give pencil strokes texture.

A pattern is a 16x16 tile of foreground and background cells anchored to
the image origin: cell ``(x, y)`` uses the tile position ``(x % 16,
y % 16)``. Foreground cells paint with the current foreground color,
background cells with the background color — swapped for right-button
strokes; see :class:`pixelpaint.canvas.CanvasWidget`.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

#: Edge length of a pattern tile in image pixels.
TILE = 16


@dataclass(frozen=True)
class Pattern:
    """One named tile of ``TILE * TILE`` boolean cells, row-major."""

    name: str
    #: ``True`` marks a foreground cell (painted with the fg color).
    cells: tuple[bool, ...]

    def is_foreground(self, x: int, y: int) -> bool:
        """Whether the pattern's foreground covers image cell ``(x, y)``."""
        return self.cells[(y % TILE) * TILE + (x % TILE)]


def _tile(predicate) -> tuple[bool, ...]:
    """Build a tile from a predicate ``predicate(x, y)`` over one period."""
    return tuple(bool(predicate(x, y)) for y in range(TILE) for x in range(TILE))


#: Plain strokes: every cell is foreground (the pencil's default).
SOLID = Pattern("Solid", _tile(lambda x, y: True))


def _bayer25(x: int, y: int) -> bool:
    """Bayer 4x4 ordered dither at exactly 25 % density."""
    matrix = (
        (0, 8, 2, 10),
        (12, 4, 14, 6),
        (3, 11, 1, 9),
        (15, 7, 13, 5),
    )
    return matrix[y % 4][x % 4] < 4


def _brick(x: int, y: int) -> bool:
    """Running-bond bricks with mortar joints."""
    if y % 4 == 0:
        return False  # horizontal joint
    offset = 4 if (y // 4) % 2 else 0
    return (x + offset) % 8 != 0  # vertical joints, offset per course


def _weave(x: int, y: int) -> bool:
    """Basket weave: horizontal and vertical strands alternate in blocks."""
    if ((x // 4) + (y // 4)) % 2 == 0:
        return y % 4 != 3
    return x % 4 != 3


def _zigzag(x: int, y: int) -> bool:
    """Zigzag lines following a triangle wave in x."""
    d = x % TILE
    t = d if d < TILE // 2 else TILE - 1 - d
    return (y + t) % 4 == 0


def _scales(x: int, y: int) -> bool:
    """Overlapping semicircular fish scales."""
    offset = 4 if (y // 8) % 2 else 0
    dx = ((x + offset) % 8) - 3
    dy = (y % 8) - 7
    return 9 <= dx * dx + dy * dy <= 15


def _waves(x: int, y: int) -> bool:
    """Two horizontal sine waves per tile."""
    base = 3.5 + 3.0 * math.sin(2 * math.pi * x / TILE)
    return abs(y - base) < 0.5 or abs(y - TILE // 2 - base) < 0.5


def _diamonds(x: int, y: int) -> bool:
    """Nested concentric diamonds."""
    center = (TILE - 1) / 2
    dd = abs(x - center) + abs(y - center)
    return int(dd // 4) % 2 == 0


def _rings(x: int, y: int) -> bool:
    """Nested concentric rings."""
    center = (TILE - 1) / 2
    r2 = (x - center) ** 2 + (y - center) ** 2
    return int(r2 // 32) % 2 == 0


def _random_tile(density_percent: int) -> tuple[bool, ...]:
    """Deterministic random tile with exactly ``density_percent`` cells up.

    The seed depends only on the density, so every session shows the same
    patterns and an icon always matches what it paints.
    """
    rng = random.Random(0x5CA11 + density_percent)
    count = round(TILE * TILE * density_percent / 100)
    foreground = set(rng.sample(range(TILE * TILE), count))
    return tuple(i in foreground for i in range(TILE * TILE))


def _build_patterns() -> tuple[Pattern, ...]:
    patterns: list[Pattern] = [SOLID]

    def add(name: str, predicate) -> None:
        patterns.append(Pattern(name, _tile(predicate)))

    # Checks and dithers
    add("Checkerboard", lambda x, y: (x // 4 + y // 4) % 2 == 0)
    add("Fine checker", lambda x, y: (x // 2 + y // 2) % 2 == 0)
    add("Dither 50 %", lambda x, y: (x + y) % 2 == 0)
    add("Dither 25 %", _bayer25)
    # Lines
    add("Horizontal lines", lambda x, y: y % 4 == 0)
    add("Vertical lines", lambda x, y: x % 4 == 0)
    add("Diagonal /", lambda x, y: (x + y) % 4 == 0)
    add("Diagonal \\", lambda x, y: (x - y) % 4 == 0)
    add("Crosshatch", lambda x, y: (x + y) % 4 == 0 or (x - y) % 4 == 0)
    # Grids and dots
    add("Mesh", lambda x, y: x % 4 == 0 or y % 4 == 0)
    add("Dot grid", lambda x, y: x % 4 == 0 and y % 4 == 0)
    # Structures
    add("Brick", _brick)
    add("Weave", _weave)
    add("Zigzag", _zigzag)
    add("Fish scales", _scales)
    add("Waves", _waves)
    add("Concentric diamonds", _diamonds)
    # Special
    add("Concentric rings", _rings)

    # Random noise at 10 % .. 100 % pixel density, deterministic per step.
    patterns += [
        Pattern(f"Random {d} %", _random_tile(d)) for d in range(10, 101, 10)
    ]
    return tuple(patterns)


#: Every selectable pattern in panel order: Solid, curated, Random 10..100 %.
PATTERNS: tuple[Pattern, ...] = _build_patterns()
