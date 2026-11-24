"""The structure of a page, read off the boxes the text recognition returns.

The recognition hands back boxes and text — a document flattened into lines. A
heading is a line like every other, a table is a pile of lines, a picture is
nothing at all. This module turns the boxes into what a reader sees: a
heading, a paragraph, a table, a figure.

That matters because the text goes on into the notes of a meeting: a slide
whose title is a heading and whose rows are a table is a slide a person can
read back; the same words as a flat list of lines is a wall.

The rules are simple and explainable, because a wrong structure is worse than
no structure:

* a line whose letters are wider than the body text is a heading — the
  average width of a character measures the size of the font, and it does so
  far more reliably than the height of the box, which grows with every
  ascender and descender;
* a wide empty lane from top to bottom separates two windows (or two
  screens, or a sidebar from the page): each side is read on its own, one
  after the other — lines that merely stand at the same height are no table;
* two or more lines side by side, repeated over several rows, are a table;
* lines that follow each other closely are one paragraph — but only where the
  text wrapped: a line ends where it was broken when it is short, when the
  next line's first word would still have fitted on it, when the next line
  starts at another left edge, or when it starts with a list mark;
* three or more "headings" in a row in the same larger font are a block in
  another font (code), not headings;
* a large empty gap between two blocks is a figure.

Nothing here needs a model: the geometry of the boxes is the evidence.
"""

from __future__ import annotations

from dataclasses import dataclass

# A line is a heading when its letters are this much wider than the body
# text. The width of a character is the size of the font. Measured on rendered
# pages (journal E52): headings 1.66–2.04; code in a monospace font 1.11–1.15
# and single menu words up to 1.18 — so 1.15 made both of them headings. The
# margin to a heading one size up is small (1.22 in test_ocr_layout); runs of
# code are caught by HEADING_RUN as well.
HEADING_FACTOR = 1.20
# ... and this one makes it the title of the page.
TITLE_FACTOR = 1.7
# Below this many characters the average width says nothing: two letters are
# not a measurement. Such a line is never a heading.
MIN_MEASURED_CHARS = 6
# The gap between two columns of a table, measured in body-text heights.
COLUMN_GAP = 1.2
# Two lines belong to the same row when their centres are this close.
ROW_TOLERANCE = 0.6
# Lines belong to one paragraph when the gap between them is below this.
PARAGRAPH_GAP = 1.6
# A gap this large means there was a picture (or a chart) between the blocks.
# A table is often followed by such a gap without a picture in it, so the
# threshold is well above the distance between two blocks of text.
FIGURE_GAP = 6.0

FIGURE_MARK = "[Bild]"

# An empty lane this wide (in body-text heights), from the top of a region to
# its bottom, separates two windows. The columns of a table stand closer; one
# whose columns stand further apart is read column by column (named on
# purpose: that is this rule's false positive).
WINDOW_GAP = 5.0
# A horizontal gap this wide may separate a bar across the top from the
# windows below it — it is only cut where that reveals windows.
BAND_GAP = 2.0
# A line shorter than this never wraps into the next one: wrapped prose fills
# a column, a label, a menu entry or an address line does not.
MIN_WRAP_CHARS = 30
# The next line starts "at the same left edge" within this many characters.
EDGE_TOLERANCE = 2.0
# What a list item starts with.
LIST_MARKS = ("•", "·", "▪", "◦", "‣", "-", "–", "—", "*", "→", "✓", "☐", "☑")
# This many heading-sized lines in a row are no headings.
HEADING_RUN = 3
# Two sides of a lane whose lines stand at the same heights this often are the
# columns of one table, not two windows: a sidebar's entries stand at another
# pitch than the text next to it, a table's cells share their rows. The false
# positive, named: a sidebar exactly in step with the text beside it.
TABLE_ALIGNMENT = 0.8


@dataclass(frozen=True)
class Box:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def height(self) -> float:
        return max(0.0, self.bottom - self.top)

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass(frozen=True)
class Line:
    text: str
    box: Box
    score: float = 1.0

    @property
    def height(self) -> float:
        return self.box.height

    @property
    def width(self) -> float:
        return max(0.0, self.box.right - self.box.left)

    def char_width(self) -> float:
        """The average width of a character — the size of the font.

        The height of the box is a poor measure: a line with descenders is
        taller than one without, and the recognition adds a little padding
        here and there. The width of a letter does not lie — it grows with
        the font and nothing else.
        """
        count = len(self.text)
        if count < MIN_MEASURED_CHARS:
            return 0.0
        return self.width / count


def box_of(points) -> Box:
    """The rectangle around the four corners of a detected text block."""
    xs = [float(point[0]) for point in points]
    ys = [float(point[1]) for point in points]
    return Box(left=min(xs), top=min(ys), right=max(xs), bottom=max(ys))


def lines_from_result(result) -> list[Line]:
    """The detected lines of a recognition result, in reading order.

    The result of the recognizer is a list of (box, text, score); the box is
    the four corners of the text block.
    """
    lines: list[Line] = []
    for entry in result or []:
        try:
            points, text, score = entry
        except (TypeError, ValueError):
            continue
        body = (text or "").strip()
        if not body:
            continue
        try:
            box = box_of(points)
        except (TypeError, ValueError, IndexError):
            continue
        lines.append(Line(text=body, box=box, score=float(score or 0.0)))
    lines.sort(key=lambda line: (round(line.box.top, 1), line.box.left))
    return lines


def body_height(lines: list[Line]) -> float:
    """The height of ordinary text — the median over all lines.

    The median, not the mean: one heading in a page must not make the whole
    page look like headings, and one tiny line must not make the body text
    look tiny.
    """
    heights = sorted(line.height for line in lines if line.height > 0)
    if not heights:
        return 1.0
    middle = len(heights) // 2
    if len(heights) % 2:
        return heights[middle]
    return (heights[middle - 1] + heights[middle]) / 2


def body_char_width(lines: list[Line]) -> float:
    """The width of a character in the body text.

    The lower quarter of the lines, not the median: a page is mostly body
    text, and a few lines in a smaller font (captions, footnotes) must not
    make the body text look bigger than it is. The quarter tolerates them
    and is not pulled down by the headings, which are few.
    """
    widths = sorted(line.char_width() for line in lines if line.char_width() > 0)
    if not widths:
        return 0.0
    if len(widths) == 1:
        return widths[0]
    position = 0.25 * (len(widths) - 1)
    lower = int(position)
    upper = min(lower + 1, len(widths) - 1)
    return widths[lower] + (widths[upper] - widths[lower]) * (position - lower)


def _rows(lines: list[Line]) -> list[list[Line]]:
    """The lines grouped into rows — what stands on one line on the page."""
    rows: list[list[Line]] = []
    unit = body_height(lines)
    for line in lines:
        if rows:
            current = rows[-1]
            reference = max(item.box.center_y for item in current)
            tolerance = ROW_TOLERANCE * max(unit, 1.0)
            if abs(line.box.center_y - reference) <= tolerance:
                current.append(line)
                continue
        rows.append([line])
    for row in rows:
        row.sort(key=lambda line: line.box.left)
    return rows


def _cells(row: list[Line], unit: float) -> list[Line]:
    """The columns of one row — a table row has more than one."""
    cells: list[Line] = []
    for line in row:
        if cells:
            gap = line.box.left - cells[-1].box.right
            if gap <= COLUMN_GAP * unit:
                cells[-1] = Line(
                    text=f"{cells[-1].text} {line.text}".strip(),
                    box=cells[-1].box,
                    score=cells[-1].score,
                )
                continue
        cells.append(line)
    return cells


def _is_heading(line: Line, unit: float) -> int:
    """0 = no heading, 1 = a heading, 2 = the title of the page."""
    if unit <= 0:
        return 0
    width = line.char_width()
    if width <= 0:
        # Too short to measure — the height is all that is left, and it is
        # only worth something next to lines of a similar length.
        return 0
    ratio = width / unit
    if ratio >= TITLE_FACTOR:
        return 2
    if ratio >= HEADING_FACTOR:
        return 1
    return 0


def _table(lines: list[list[str]]) -> str:
    """A Markdown table. The first row is the header."""
    if not lines:
        return ""
    width = max(len(row) for row in lines)
    padded = [list(row) + [""] * (width - len(row)) for row in lines]
    head, *rest = padded
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join(["---"] * width) + " |"]
    out += ["| " + " | ".join(row) + " |" for row in rest]
    return "\n".join(out)


def _gaps(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The empty stretches between intervals on one axis, as (start, end)."""
    gaps: list[tuple[float, float]] = []
    end: float | None = None
    for start, stop in sorted(intervals):
        if end is not None and start > end:
            gaps.append((end, start))
        end = stop if end is None else max(end, stop)
    return gaps


def _regions(lines: list[Line], unit: float) -> list[list[Line]]:
    """The page cut into the windows it shows, in reading order.

    A recursive XY cut: first the widest empty lane from top to bottom (two
    windows side by side), each side cut again; where there is none, the page
    is cut at its wide horizontal gaps — a bar across the top — but only if one
    of the bands then shows windows. Otherwise the region is one window.
    """
    if len(lines) < 2:
        return [lines]
    lanes = [gap for gap in _gaps([(line.box.left, line.box.right) for line in lines])
             if gap[1] - gap[0] >= WINDOW_GAP * unit]
    for start, end in sorted(lanes, key=lambda gap: gap[0] - gap[1]):
        cut = (start + end) / 2
        left = [line for line in lines if line.box.right <= cut]
        right = [line for line in lines if line.box.right > cut]
        if _in_step(left, right, unit):
            continue  # the columns of a table: their rows are one
        return _regions(left, unit) + _regions(right, unit)
    cuts = [(start + end) / 2 for start, end in _gaps([(line.box.top, line.box.bottom) for line in lines])
            if end - start >= BAND_GAP * unit]
    if cuts:
        bands: list[list[Line]] = []
        for low, high in zip([float("-inf"), *cuts], [*cuts, float("inf")]):
            band = [line for line in lines if low < line.box.center_y <= high]
            if band:
                bands.append(band)
        parts = [region for band in bands for region in _regions(band, unit)]
        if len(parts) > len(bands):
            return parts
    return [lines]


def _in_step(left: list[Line], right: list[Line], unit: float) -> bool:
    """Do the lines on both sides of a lane stand at the same heights?"""
    if len(left) < 2 or len(right) < 2:
        return False
    tolerance = ROW_TOLERANCE * max(unit, 1.0)

    def share(side: list[Line], other: list[Line]) -> float:
        partnered = sum(
            1 for line in side if any(abs(line.box.center_y - mate.box.center_y) <= tolerance for mate in other)
        )
        return partnered / len(side)

    return min(share(left, right), share(right, left)) >= TABLE_ALIGNMENT


def _blocks(lines: list[Line], unit: float) -> list[tuple[str, object, float, float]]:
    """The blocks of one region: a table (rows with columns) or a single line."""
    rows = _rows(lines)
    blocks: list[tuple[str, object, float, float]] = []
    index = 0
    while index < len(rows):
        cells = _cells(rows[index], unit)
        if len(cells) > 1:
            # A row with columns — maybe a table. It is one when the next rows
            # have columns too.
            table_rows: list[list[str]] = [[cell.text for cell in cells]]
            top = min(cell.box.top for cell in cells)
            bottom = max(cell.box.bottom for cell in cells)
            index += 1
            while index < len(rows):
                next_cells = _cells(rows[index], unit)
                if len(next_cells) <= 1:
                    break
                table_rows.append([cell.text for cell in next_cells])
                bottom = max(bottom, max(cell.box.bottom for cell in next_cells))
                index += 1
            blocks.append(("table", table_rows, top, bottom))
            continue
        line = cells[0]
        blocks.append(("text", line, line.box.top, line.box.bottom))
        index += 1
    return blocks


def _headings(blocks, size_unit: float, unit: float) -> list[int]:
    """The heading level of each block; a run of heading-sized lines is none.

    A monospace font has letters about a fifth wider than the body text, so
    every line of code measures like a heading. A heading stands alone (one
    line, two at most); three or more in a row, close together, are a block
    written in another font.
    """
    levels = [_is_heading(payload, size_unit) if kind == "text" else 0 for kind, payload, _t, _b in blocks]
    index = 0
    while index < len(blocks):
        if not levels[index]:
            index += 1
            continue
        end = index + 1
        while (
            end < len(blocks)
            and levels[end]
            and blocks[end][2] - blocks[end - 1][3] <= PARAGRAPH_GAP * unit
        ):
            end += 1
        if end - index >= HEADING_RUN:
            for position in range(index, end):
                levels[position] = 0
        index = end
    return levels


def _wraps_into(previous: Line, line: Line, char_width: float) -> bool:
    """Did the text wrap from `previous` into `line` — or was it broken there?

    Wrapped prose fills its column: the previous line is long, the next one
    starts at the same left edge, and its first word would not have fitted
    into what was left of the previous line. Anything else is a break someone
    made — a list, an address, code — and the line keeps its own line.
    """
    if line.text.startswith(LIST_MARKS):
        return False
    if len(previous.text) < MIN_WRAP_CHARS:
        return False
    width = char_width or (previous.width / max(len(previous.text), 1))
    if abs(line.box.left - previous.box.left) > EDGE_TOLERANCE * width:
        return False
    first_word = line.text.split(maxsplit=1)[0]
    room = max(previous.box.right, line.box.right) - previous.box.right
    return room < (len(first_word) + 1) * width


def _render(blocks, levels: list[int], unit: float, size_unit: float) -> list[str]:
    """The blocks of one region as Markdown parts."""
    out: list[str] = []
    previous_bottom: float | None = None
    previous_kind = ""
    previous_line: Line | None = None
    # Whether the last part is a heading this module made — not whether its
    # text starts with "#": a recognised "# TODO" is text.
    previous_heading = False
    for (kind, payload, _top, bottom), heading in zip(blocks, levels):
        if kind == "table":
            # A table often has whitespace above it — that is not a picture.
            out.append(_table(payload))
            previous_bottom = bottom
            previous_kind = kind
            previous_line = None
            previous_heading = False
            continue
        line: Line = payload
        if previous_bottom is not None:
            gap = line.box.top - previous_bottom
            if gap > FIGURE_GAP * unit:
                # A wide gap means something stood between the two blocks.
                # A table often has such a gap above it — that is not a
                # picture, so the marker is only set when the block after the
                # gap is text.
                out.append(FIGURE_MARK)
                previous_heading = False
            elif (
                gap <= PARAGRAPH_GAP * unit
                and out
                and out[-1]
                and not previous_heading
                and heading == 0
                and previous_kind == "text"
                and previous_line is not None
            ):
                # The same block. Where the text wrapped, the previous line
                # continues here; where it was broken, this line keeps its own
                # line. A heading ends the block — it starts a new one.
                joint = " " if _wraps_into(previous_line, line, size_unit) else "\n"
                out[-1] = f"{out[-1]}{joint}{line.text}".strip()
                previous_bottom = line.box.bottom
                previous_line = line
                continue
        if heading == 2:
            out.append(f"# {line.text}")
        elif heading == 1:
            out.append(f"## {line.text}")
        else:
            out.append(line.text)
        previous_heading = heading > 0
        previous_bottom = line.box.bottom
        previous_kind = kind
        previous_line = line
    return out


def structure(lines: list[Line]) -> str:
    """The page as Markdown: windows, headings, paragraphs, tables, figures."""
    if not lines:
        return ""
    # One yardstick for the whole page: a window with three short lines is no
    # measurement of the font.
    unit = body_height(lines)
    regions = [_blocks(region, unit) for region in _regions(lines, unit)]

    # The body text is measured on the lines that are not in a table: the
    # cells of a table are written in their own, usually smaller, font.
    text_lines = [payload for blocks in regions for kind, payload, _t, _b in blocks if kind == "text"]
    size_unit = body_char_width(text_lines)

    out: list[str] = []
    for blocks in regions:
        out += _render(blocks, _headings(blocks, size_unit, unit), unit, size_unit)
    # Two empty lines between the blocks: the notes read better with them.
    return "\n\n".join(part for part in out if part).strip()


def from_result(result) -> str:
    """The recognised page as structured text."""
    return structure(lines_from_result(result))
