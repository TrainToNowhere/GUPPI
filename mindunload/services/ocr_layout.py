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
* two or more lines side by side, repeated over several rows, are a table;
* lines that follow each other closely are one paragraph;
* a large empty gap between two blocks is a figure.

Nothing here needs a model: the geometry of the boxes is the evidence.
"""

from __future__ import annotations

from dataclasses import dataclass

# A line is a heading when its letters are this much wider than the body
# text. The width of a character is the size of the font.
HEADING_FACTOR = 1.15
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


def structure(lines: list[Line]) -> str:
    """The page as Markdown: headings, paragraphs, tables, figures."""
    if not lines:
        return ""
    unit = body_height(lines)
    rows = _rows(lines)

    # The blocks of the page: a table (rows with columns) or a single line.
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

    # The body text is measured on the lines that are not in a table: the
    # cells of a table are written in their own, usually smaller, font.
    text_lines = [payload for kind, payload, _t, _b in blocks if kind == "text"]
    size_unit = body_char_width(text_lines)

    out: list[str] = []
    previous_bottom: float | None = None
    previous_kind = ""
    for kind, payload, _top, bottom in blocks:
        if kind == "table":
            # A table often has whitespace above it — that is not a picture.
            out.append(_table(payload))
            previous_bottom = bottom
            previous_kind = kind
            continue
        line: Line = payload
        heading = _is_heading(line, size_unit)
        if previous_bottom is not None:
            gap = line.box.top - previous_bottom
            if gap > FIGURE_GAP * unit:
                # A wide gap means something stood between the two blocks.
                # A table often has such a gap above it — that is not a
                # picture, so the marker is only set when the block after the
                # gap is text.
                out.append(FIGURE_MARK)
            elif (
                gap <= PARAGRAPH_GAP * unit
                and out
                and out[-1]
                and not out[-1].startswith("#")
                and heading == 0
                and previous_kind == "text"
            ):
                # The same paragraph: the previous line continues here. A
                # heading ends the paragraph — it starts a new one.
                out[-1] = f"{out[-1]} {line.text}".strip()
                previous_bottom = line.box.bottom
                continue
        if heading == 2:
            out.append(f"# {line.text}")
        elif heading == 1:
            out.append(f"## {line.text}")
        else:
            out.append(line.text)
        previous_bottom = line.box.bottom
        previous_kind = kind

    # Two empty lines between the blocks: the notes read better with them.
    return "\n\n".join(part for part in out if part).strip()


def from_result(result) -> str:
    """The recognised page as structured text."""
    return structure(lines_from_result(result))
