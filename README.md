# PixelPaint

A paint application built with [PySide6](https://www.qt.io/qt-for-python).

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)

## Setup

```bash
uv sync
```

## Run

```bash
uv run pixelpaint
```

## Save and Load

Images are saved as PixelPaint project files with the `.ppaint` extension
(File ▸ Save, Ctrl+S / File ▸ Open..., Ctrl+O). The format is a simple
binary container: a small header with the image size, layer count and active
layer, followed by every layer's visibility flag and its pixels encoded as
PNG. See `pixelpaint/fileformat.py` for details.

The first save asks where to store the file; further Ctrl+S presses keep
writing to it.

**Import...** (File ▸ Import..., Ctrl+I) reads an external raster image —
PNG, JPEG, BMP, GIF or WebP, detected from the file content rather than
the extension — and opens it as a new project sized exactly to the
picture: the image lands on layer 1 with an all-empty stack above it.
Opaque formats come in fully opaque, GIF palette transparency is kept.
The current document is replaced (like Open, without a confirmation
prompt), but the imported file is not associated as the project file:
the document stays untitled, so Ctrl+S asks for a name and quitting
prompts for the unsaved work.

**Export PNG...** (File ▸ Export PNG..., Ctrl+Shift+E) writes the
*flattened* image — all visible layers composited bottom-up, exactly as
displayed, with hidden layers left out and unpainted cells staying
transparent — to a plain `.png` file of your choosing. The dialog
suggests the project's name with a `.png` extension next to it (or
`untitled.png` in your home folder). Exporting is not saving: the
project stays untitled or keeps its `.ppaint` file and unsaved state.

## Tools

The drawing tool buttons sit to the right of the mirror modes; exactly
one is active. Beside the cursor coordinate display, a readout always
shows the active tool's current adjustable settings — area size and
shape, spray density, blur strength, rectangle rounding and angle, fill
or outline mode, selection and replace tolerance — or just the tool's
name where there is nothing to adjust. The **pencil** (shortcut ``p``) paints single cells —
left mouse button with the foreground color, right button with the
background color. The **brush** (shortcut ``b``) is the painting twin
of the eraser: it paints a sized square or circular footprint around the
cursor in the pattern colors — keys ``1`` … ``9`` set the area size and
**Tab** toggles square/circle, exactly like the erase tool but with its
own independent settings. Strokes are interpolated without gaps, textured
per cell by the selected pattern (right button swaps the colors), respect
"Keep background", mirror modes and an active selection, and one stroke
stays one undo step; the hover outline marks the whole footprint. The
**spray** (shortcut ``a``) is a random-dot airbrush over the same
kind of footprint: at every step along the drag each area cell paints
with a probability set by the density level — keys ``1`` … ``9`` resize
the area, ``,`` / ``.`` step density between 1 and 9 (default ``3``,
≈4 % … 36 % per cell), Tab toggles square/circle — so slower strokes get
denser, like a real airbrush. Colors, patterns, mirrors, selection and
undo behave exactly as with the brush. While another tool is selected
these keys stay inert for it. The **line** (shortcut ``l``) draws straight lines:
press to set the start, drag for a live preview and release to commit;
holding Shift snaps the line to horizontal, vertical or 45° diagonals.
Lines respect the selected pattern, "Keep background" and the mirror
modes — one line is one undo step. The **erase** tool (shortcut ``e``)
removes pixels instead of adding them: both mouse buttons clear the
active layer to transparency, ignoring the pattern and "Keep
background". While it is selected, keys ``1`` … ``9`` set the size of
the erase area — ``1`` erases a single pixel, larger values grow the
square block around the cursor — and **Tab** toggles the shape between
that full square and its inscribed circle (size 1 is always exactly one
pixel). The hover outline marks every cell the area would erase, mirror
modes permitting, and one erase stroke is one undo step. The **blur**
tool (shortcut ``u``) softens pixels instead of removing them: dragging
averages the area around its path — and its mirror copies — with weights
that decay geometrically outward, so a thin line turns into a smooth
pyramid: a softened core, roughly halved flanks per cell and a gentle
tail that fades out instead of stopping at a hard border. Solid areas
are exactly unchanged by it. Keys ``1`` … ``9`` set the area size,
**`,` / `.`** set the blur strength (how much of the smoothed result is
blended over the current pixels — the default level 3 only nudges
gently while level 9 applies the full gradient), and **Tab** toggles a
wider rounder spread versus the tighter diamond one. Fully transparent cells count
in the average, so colors feather into empty areas and edges gain soft
semi-transparent fringes (the fringe colors stay true rather than
darkening). Size ``1`` changes nothing, one drag is one undo step, and
an active selection confines the blur like every other painting tool.
The **rectangle** (shortcut ``r``) drags out a rectangle from corner to corner:
press sets one corner, dragging shows a live preview of the exact result
and releasing commits it as one undo step. While it is selected, keys
``1`` … ``9`` set the corner rounding — each level enlarges the quarter
circle that cuts the corners (the radius in cells equals the level), so
the corners grow smoothly rounder — ``0`` restores sharp corners — `,` / `.`
rotate the shape around its center in 15° steps (counterclockwise /
clockwise), and **F** toggles between a filled rectangle and a one-cell
outline. The keys reshape the preview even while a drag is running, but
every completed rectangle resets the tool: each new one starts at angle
0°, with sharp corners and unfilled; during a rectangle drag the digit
keys round corners instead of sizing the erase area. Rotated rounded
corners are rasterized by area coverage, so their arcs stay smooth
staircase lines without spikes or gaps at any angle. The outline is
always a continuous border exactly one cell wide — at any rotation angle
— and never spreads beyond the filled silhouette. Filled areas
and outlines are textured by the selected pattern (foreground cells take
the foreground color, background cells the background color, right mouse
button swapped) and respect "Keep background"; mirrored rectangles paint
every copy at once. While another tool is selected, the size keys do
nothing and Tab keeps its normal focus behavior. The **oval**
(shortcut ``o``) drags out an ellipse from corner to corner with the
same press-preview-release flow: releasing commits it as one undo step.
While it is selected, `,` / `.` rotate the shape around its center in
15° steps (counterclockwise / clockwise — for a perfect circle this
still visibly rotates its staircase edge and pattern texture), **F**
toggles between a filled oval and a one-cell outline, and holding
**Shift** snaps the drag to a perfect circle. The keys reshape the
preview even mid-drag, and every completed oval resets the tool to
angle 0° and unfilled. Outlines are continuous borders exactly one cell
wide at any rotation angle, filled ovals take the selected pattern
(right mouse button swapped) and respect "Keep background", mirrored
ovals paint every copy at once, and while another tool is selected the
oval keys stay inert. The **fill** (shortcut ``g``) floods the area
under the cursor: clicking paints every connected cell of exactly the
clicked color — including transparent areas of an empty canvas — with
the currently selected pattern, its tile roles anchored at the image
origin just like every other stroke. Dragging fills every new area
entered along the way, and a whole click or drag is one undo step. The
right mouse button swaps the colors, "Keep background" skips
background-colored cells, mirror modes fill all mirrored copies of the
area at once, and clicking an area that already matches does nothing —
not even an empty undo entry. The **gradient** (shortcut ``d``) drags
out a ramp axis: every cell of the image takes its color from where it
projects onto the drag line — foreground at the start, background at
the end, clamped beyond — so releasing commits a whole-image gradient
as one undo step. By default the colors blend smoothly; ``F`` switches
to a two-color mode that keeps only pure foreground and background
pixels, arranged by a 4×4 Bayer ordered dither whose dot density
follows the ramp (the keys work mid-drag too, restyling the live
preview). Holding **Shift** snaps the axis to horizontal, vertical or
45° diagonals. The right mouse button swaps the endpoint colors,
"Keep background" skips cells that resolve to the exact background
color, mirror modes paint every mirrored copy in its source cell's
color, and every completed gradient resets the tool to smooth mode. The
**radial gradient** (shortcut ``j``) behaves like the oval tool instead:
drag corner to corner for an ellipse whose cells fill with a ramp from
the foreground color at the center to the background color at the rim —
only cells inside the ellipse are painted, everything outside stays
untouched. Live preview, release-to-commit and one undo step work as
with the oval; ``,`` / ``.`` rotate the ellipse around its center in 15°
steps — boundary and iso-color contours turn together, so tilted ramp
staircases read just like the oval's rotated edge (for a perfect circle
only the rasterized edge turns) — holding **Shift** snaps the drag to a
perfect circle, ``F`` toggles between smooth blending and the same
two-color Bayer dither as the linear gradient (its own mode, independent
of the linear's), and the right mouse button swaps the colors so the
background sits at the center. "Keep background" skips cells resolving
to the exact background color, mirror modes paint every mirrored copy
in its source cell's color, and every completed radial gradient resets
the tool to smooth mode and angle 0°. The
**select** (shortcut ``s``) drags out a *selection* instead of painting:
press sets one corner, dragging shows the exact cells live and releasing
commits them — marked by an alternating black/white stipple border that
stays visible in every other tool too. While it is selected, `,` / `.`
rotate the rectangle around its center in 15° steps even mid-drag (and
every committed selection resets to angle 0°), and holding **Shift**
snaps the drag to a square. A click without any movement or a right-click
deselects everything, as does **Esc**. The **oval select** (shortcut ``t``)
is its elliptical twin: dragging corner to corner selects every cell
inside the ellipse the corners bound — the very shape the oval tool paints
— with `,` / `.` turning it ±15° around its center and **Shift** snapping
to a perfect circle, live through the same stipple preview; release
commits exactly the cells shown. See the next section for what an
active selection does. The **color select** (shortcut ``w``) picks
areas by color instead of shape: keys ``0`` … ``9`` set its strength —
how far from the clicked pixel's color a cell may differ to still join
the selection, from exactly equal colors only (``0``, the bucket fill's
border) up to clearly shaded variants (``9``; default ``3``) — while even
the top level stays well short of plainly different colors or empty
canvas, so a click never grabs the whole image. Each left click then
selects the connected area around the cursor whose colors stay within
that tolerance of the clicked one. **Shift+click** adds another
area to the current selection and **Alt+click** subtracts one from it; a
right-click deselects everything. While hovering, the exact area the next
click would select is tinted live (reddish while Alt signals
subtraction), and the strength persists across selections — unlike the
shape tools' settings — so you can click through an image at one level.
While another tool is selected the strength keys stay inert. The **color replace** (shortcut ``c``) is a one-click palette swap across the
whole active layer: clicking samples the color under the cursor and every
pixel of that color anywhere on the active layer — not just a connected
area — turns into the plain foreground color, right button the background
one. Keys ``0`` … ``9`` set its strength on the same scale as the wand's
(its own level, default ``3``), so ``0`` swaps only exactly equal colors
while higher levels also catch shaded variants; even at ``9`` plainly
different colors stay untouched. Clicking empty canvas replaces all
transparent cells, an active selection narrows the swap to its inside
(clicks outside do nothing), and a replace that changes nothing adds no
undo step. One click is one undo step regardless of how many pixels move.
The **color picker** (shortcut ``i``) is an eyedropper: a left click copies the
color under the cursor into the foreground color, a right click into the
background one — sampled from the *composited view*, so it always takes
what you actually see across all visible layers (hidden layers included
not at all, semi-transparent pixels blended), and while hovering the
toolbar readout previews the exact color as ``col : row #RRGGBB``. The
tool stays active for further picks; it changes no pixels, never touches
the undo history or the selection, and works with a selection active. The
**move** (shortcut ``v``) drags existing pixels around instead of
painting new ones: pressing grabs the movable content — the selected
cells of the active layer, or all its painted pixels when nothing is
selected — and dragging shifts it by whole cells so pixel art stays
crisply on the grid; holding **Shift** constrains the drag to exactly
horizontal or vertical. While dragging, a live preview shows the exact
result: vacated cells reveal the layers below, and content hanging over
an image edge or outside an active selection is clipped away in preview
and commit alike. Releasing commits the move as one undo step; a drag
that changes nothing — released without movement, or shifting an evenly
patterned area onto itself — leaves no empty history entry. **Esc** drops
a running drag unchanged, a right-click deselects as everywhere else, and
clicking a hidden or fully transparent layer grabs nothing. Mirror modes
do not apply; like the clipboard tools, moving manipulates the pixels
directly. The
**hand** (shortcut ``h``) pans the view: with zoomed-in images parts
can extend beyond the window, and dragging then shifts the image around
(open/closed hand cursor). Panning changes nothing in the document — no
pixels, no undo entry — and the offset is clamped so at least a strip of
the image always stays on screen; a new or loaded image starts centered
again.

## Selection

A selected area is marked by a stippled border; while one is active,
**every painting tool applies inside it only** — pencil, eraser, line,
rectangle, oval, fill and gradient all skip cells outside, so strokes,
floods and ramps simply stop at the selection border (the bucket does
nothing when clicked outside). This holds for selections of any origin: a dragged rectangle or oval and
an area grown around a clicked pixel by the color select tool all confine
painting to their inside. Layer panel
operations like clearing or merging a layer are not constrained.

The Edit menu offers the usual clipboard commands: **Copy** (Ctrl+C)
grabs the selected cells of the active layer, **Cut** (Ctrl+X) additionally
erases them — one undo step — and **Paste** (Ctrl+V) places the copied
content interactively: it follows the cursor as a translucent preview
until a left click commits it at that position (again one undo step,
clipped to the image bounds and to an active selection); right-click,
**Esc** or switching tools cancels the placement. The clipboard keeps the
selection's exact shape — rotated selections included — and survives
creating or opening another image.

**Select All Pixels** (Ctrl+A) selects every painted cell of the active
layer — fully and semi-transparent pixels alike, hidden layers included
— replacing any current selection, so blurring, moving or copying then
applies to exactly the drawn content; an empty layer selects nothing.

**Invert Selection** (Ctrl+Shift+I) swaps selected and unselected cells:
whatever was inside becomes outside and vice versa, so inverting twice
restores the original; with nothing selected it selects the whole image.
Because a rotated rectangle's complement is no longer a rectangle,
selections are stored as cell sets — inverting a 30° selection yields the
entire image minus that slanted shape, and painting stays inside it
precisely. **Clear Selection** (Ctrl+Shift+A) or pressing **Esc**
deselects everything; Esc first aborts a running selection drag or paste
placement instead, whichever is pending. New or loaded images start
without a selection.

The two toolbar buttons right of the drawing tools — or **Alt+←** /
**Alt+→** — rotate the active layer's content 90° counterclockwise/
clockwise (left button CCW, right CW) — one undoable step, working on
hidden layers too.
Without a selection the whole layer turns around the image center; on a
non-square image the rotated content no longer fits the frame, so pixels
landing outside it are dropped. With an active selection only its cells
take part: they spin in place around the center of the selection's
bounding box, unselected cells inside that box read as transparent and
cells left behind become transparent again — revealing the layers below
just like a Move drag. A rotation that changes nothing (an empty layer,
a perfectly symmetric pattern) leaves no empty history entry.

The two buttons right of the rotate pair — or **Alt+H** / **Alt+V** —
mirror the active layer's content horizontally (left ↔ right) or
vertically (top ↔ bottom), again one undoable step that works on hidden
layers and never changes the image size. Without a selection the whole
layer flips at the image's center line; with an active selection only
its cells take part, flipping in place inside the selection's bounding
box exactly like a rotation does. A flip that changes nothing (content
already symmetric across the axis) leaves no empty history entry.

## Patterns

Below the palette a grid offers 29 paint patterns based on a 16×16 tile
that is anchored at the image origin, so every cell has a fixed pattern
role. Strokes are textured by the selected tile: foreground cells of the
pattern take the foreground color, background cells the background
color; with the right mouse button the two colors are swapped. The first
swatch, *Solid*, draws plain strokes and is selected by default. Ten
random patterns add pixel densities from 10 % to 100 % — always the same
tile per density, so an icon always matches what it paints.

The **Keep background** checkbox makes strokes skip every pixel that
would be painted in the background color — only foreground pixels are
drawn over existing content. Patterns compose with the mirror modes and
with undo (one stroke stays one step).

## Mirror Painting

The mirror toolbar paints every stroke symmetrically: **horizontal**
(left ↔ right), **vertical** (top ↔ bottom), **both axes** at once, or
**45° mandala symmetry** (both axes plus both diagonals). Select a mode
with its button — the leftmost, a crossed circle, turns mirroring off again; ``M`` /
``Shift+M`` cycle through the modes. Mirrored strokes stay a single undo
step, and while hovering, every cell a stroke would hit is outlined as a
preview. On non-square images the diagonal copies that would leave the
image are skipped.

The left end of the toolbar shows the cursor position as ``column : row``
in the same 1-based numbering as the grid labels; it stays blank while
the pointer is outside the image.

## Configuration

The file `config.ini` in the project root controls the default window size:

```ini
[window]
width = 1200
height = 800
```

Missing or invalid values fall back to built-in defaults.
