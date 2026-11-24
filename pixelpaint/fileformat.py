"""The ``.ppaint`` project file format: save and load whole layer stacks.

A file starts with a fixed header followed by one record per layer::

    Offset  Size          Field
    0       4             Magic "PPNT"
    4       1             Format version (currently 1)
    5       4             Image width  (uint32, little endian)
    9       4             Image height (uint32, little endian)
    13      1             Layer count (equals LAYER_COUNT)
    14      1             Active layer index
    15      ...           Per layer:
        1                     Visible flag (0 or 1)
        4                     PNG data length in bytes (uint32, little endian)
        N                     Layer image encoded as PNG

Storing each layer as PNG keeps the format simple and portable; Qt handles
the encoding, and empty layers compress to almost nothing.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage

from pixelpaint.layers import LAYER_COUNT, LayerStack

#: File name extension of PixelPaint project files (including the dot).
SUFFIX = ".ppaint"

#: File-name filter for save and open dialogs.
FILE_FILTER = "PixelPaint image (*.ppaint)"

#: File-name filter for the PNG export dialog.
EXPORT_FILTER = "PNG image (*.png)"

#: File-name filter for the image import dialog; the loader sniffs the
#: actual format from the file content, so these are only what the dialog
#: offers to show (all formats Qt's built-in image plugins decode).
IMPORT_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"

_MAGIC = b"PPNT"
_VERSION = 1
_HEADER = struct.Struct("<4sBII")  # magic, version, width, height
_LAYER_HEAD = struct.Struct("<BI")  # visible flag, PNG byte count

#: Sanity limit for header dimensions; keeps corrupt files cheap to reject.
_MAX_DIMENSION = 8192


class FileFormatError(Exception):
    """Raised when a file cannot be read as a PixelPaint project."""


@dataclass(frozen=True)
class Project:
    """The contents of one ``.ppaint`` file, ready to apply to a canvas."""

    width: int
    height: int
    active_index: int
    #: One ``(image, visible)`` pair per layer, bottommost first.
    layers: list[tuple[QImage, bool]]


def save_image(stack: LayerStack, path: str) -> None:
    """Write all layers of ``stack`` to ``path`` in the ``.ppaint`` format."""
    if not stack.is_ready:
        raise FileFormatError("There is no image to save.")

    with open(path, "wb") as file:
        file.write(_HEADER.pack(_MAGIC, _VERSION, stack.width, stack.height))
        file.write(bytes([LAYER_COUNT, stack.active_index]))
        for index in range(LAYER_COUNT):
            layer = stack.layer(index)
            png = _to_png(layer.image)
            file.write(_LAYER_HEAD.pack(1 if layer.visible else 0, len(png)))
            file.write(png)


def export_png(stack: LayerStack, path: str) -> None:
    """Write the flattened image of ``stack`` to ``path`` as a PNG.

    All visible layers are composited bottom-up first (see
    :meth:`pixelpaint.layers.LayerStack.flatten`), so hidden content is
    left out and cells no visible layer paints stay transparent in the
    result. The project itself is never touched: exporting does not
    change the undo history or what a later save would write.
    """
    if not stack.is_ready:
        raise FileFormatError("There is no image to export.")
    image = stack.flatten()
    if not image.save(path, "PNG"):
        raise FileFormatError(f"Could not write the PNG to:\n{path}")


def load_image(path: str) -> Project:
    """Read a ``.ppaint`` file and return its :class:`Project` contents.

    Raises :class:`FileFormatError` (with a readable message) for missing,
    corrupt or foreign files; the caller's current state is never touched.
    """
    try:
        with open(path, "rb") as file:
            blob = file.read()
    except OSError as error:
        raise FileFormatError(f"Could not read the file:\n{error}") from error

    offset = 0
    header_size = _HEADER.size + 2  # fixed header plus layer/active bytes
    if len(blob) < header_size:
        raise FileFormatError("The file is truncated or empty.")

    magic, version, width, height = _HEADER.unpack_from(blob, offset)
    offset += _HEADER.size
    if magic != _MAGIC:
        raise FileFormatError("This is not a PixelPaint file (.ppaint).")
    if version != _VERSION:
        raise FileFormatError(f"Unsupported .ppaint format version {version}.")
    if not (1 <= width <= _MAX_DIMENSION and 1 <= height <= _MAX_DIMENSION):
        raise FileFormatError(f"Implausible image size {width} x {height}.")

    layer_count, active_index = blob[offset], blob[offset + 1]
    offset += 2
    if layer_count != LAYER_COUNT:
        raise FileFormatError(
            f"The file holds {layer_count} layers; this build uses {LAYER_COUNT}."
        )
    if not 0 <= active_index < LAYER_COUNT:
        raise FileFormatError(f"Invalid active layer index {active_index}.")

    layers: list[tuple[QImage, bool]] = []
    for number in range(layer_count):
        if offset + _LAYER_HEAD.size > len(blob):
            raise FileFormatError("The file ends in the middle of a layer.")
        visible, png_size = _LAYER_HEAD.unpack_from(blob, offset)
        offset += _LAYER_HEAD.size
        png = blob[offset : offset + png_size]
        offset += png_size
        if len(png) != png_size:
            raise FileFormatError(f"Layer {number + 1} is truncated.")

        image = QImage.fromData(png)
        if image.isNull():
            raise FileFormatError(f"Layer {number + 1} holds corrupt image data.")
        if image.width() != width or image.height() != height:
            raise FileFormatError(
                f"Layer {number + 1} has size "
                f"{image.width()} x {image.height()}, expected {width} x {height}."
            )
        layers.append((image, bool(visible)))

    return Project(width=width, height=height, active_index=active_index, layers=layers)


def import_image(path: str) -> Project:
    """Read a raster image file and return it as a fresh :class:`Project`.

    The format is sniffed from the file content (PNG, JPEG, BMP, GIF, WebP
    — whatever Qt's image plugins decode), so the extension is only a
    dialog hint. The picture becomes the bottommost visible layer with an
    all-empty stack above it and layer 1 active, sized exactly to the
    image; opaque formats (JPEG) come in fully opaque, palette
    transparency (GIF) is preserved.

    Raises :class:`FileFormatError` (with a readable message) for missing,
    undecodable or implausibly large files.
    """
    try:
        with open(path, "rb") as file:
            blob = file.read()
    except OSError as error:
        raise FileFormatError(f"Could not read the file:\n{error}") from error

    image = QImage.fromData(blob)
    if image.isNull():
        raise FileFormatError("This file is not a readable image.")
    width, height = image.width(), image.height()
    if not (1 <= width <= _MAX_DIMENSION and 1 <= height <= _MAX_DIMENSION):
        raise FileFormatError(f"Implausible image size {width} x {height}.")

    image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    layers: list[tuple[QImage, bool]] = [(image, True)]
    for _ in range(LAYER_COUNT - 1):
        blank = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        blank.fill(Qt.GlobalColor.transparent)
        layers.append((blank, True))
    return Project(width=width, height=height, active_index=0, layers=layers)


def _to_png(image: QImage) -> bytes:
    """Encode ``image`` as PNG bytes."""
    buffer = QByteArray()
    device = QBuffer(buffer)
    device.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(device, "PNG"):
        raise FileFormatError("Could not encode a layer as PNG.")
    device.close()
    return bytes(buffer)


def content_fingerprint(stack: LayerStack) -> bytes:
    """A hash identifying the exact current state of ``stack``.

    Covers image size, active layer and every layer's visibility plus all
    pixel bytes, so it changes whenever anything a save would store is
    added or removed. Compare two fingerprints to decide whether content
    written to disk is still up to date.
    """
    if not stack.is_ready:
        return hashlib.sha256(b"pixelpaint-empty").digest()
    digest = hashlib.sha256()
    digest.update(struct.pack("<IIBB", stack.width, stack.height, LAYER_COUNT, stack.active_index))
    for index in range(LAYER_COUNT):
        layer = stack.layer(index)
        digest.update(b"\x01" if layer.visible else b"\x00")
        image = layer.image
        digest.update(bytes(image.constBits()))
    return digest.digest()
