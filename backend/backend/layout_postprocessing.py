"""Expand detected layout regions into a complete, non-overlapping page layout."""

from dataclasses import dataclass
from math import isfinite


@dataclass
class _Band:
    top: float
    bottom: float
    original_area: float
    original_index: int
    label: str


def expand_layout_boxes(blocks, img_width, img_height):
    """Return full-width regions as dictionaries with coordinates and type.

    Blocks expose ``coordinates`` (x1, y1, x2, y2) and ``type``. Expanding
    horizontally makes any boxes with overlapping vertical intervals overlap;
    merge each connected group and keep the largest original detection's label.
    Equal areas favor the earlier input block. Merely touching intervals do not
    overlap.

    Split vertical gaps at their midpoints and extend the first/last regions to
    the page edges, then merge consecutive regions with the same label. Ignore
    non-finite, inverted, empty and off-page detections; use a full-page Text
    region if none remain. Inputs are never modified.
    """
    width, height = float(img_width), float(img_height)
    if not (isfinite(width) and isfinite(height) and width > 0 and height > 0):
        raise ValueError("Page width and height must be positive, finite numbers")

    bands = []
    for index, block in enumerate(blocks):
        x1, y1, x2, y2 = map(float, block.coordinates)
        if not all(isfinite(value) for value in (x1, y1, x2, y2)):
            continue
        if x2 <= x1 or y2 <= y1:
            continue
        original_area = (x2 - x1) * (y2 - y1)
        left, right = max(0.0, x1), min(width, x2)
        top, bottom = max(0.0, y1), min(height, y2)
        if right <= left or bottom <= top:
            continue
        bands.append(_Band(top, bottom, original_area, index, block.type))

    if not bands:
        return [{"coordinates": [0.0, 0.0, width, height], "type": "Text"}]

    bands.sort(key=lambda band: (band.top, band.original_index))
    merged = []
    for band in bands:
        if not merged or band.top >= merged[-1].bottom:
            merged.append(band)
            continue

        current = merged[-1]
        current.bottom = max(current.bottom, band.bottom)
        # Keep the winning detection's area, never the expanded/merged area.
        if band.original_area > current.original_area or (
            band.original_area == current.original_area
            and band.original_index < current.original_index
        ):
            current.original_area = band.original_area
            current.original_index = band.original_index
            current.label = band.label

    result = []
    top = 0.0
    for index, band in enumerate(merged):
        bottom = height
        if index + 1 < len(merged):
            next_top = merged[index + 1].top
            bottom = band.bottom + (next_top - band.bottom) / 2.0
        # Every region meets the previous one at the shared vertical boundary.
        if result and result[-1]["type"] == band.label:
            result[-1]["coordinates"][3] = bottom
        else:
            result.append({"coordinates": [0.0, top, width, bottom], "type": band.label})
        top = bottom

    return result
