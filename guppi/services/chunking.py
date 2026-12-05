"""An entry cut into the passages the vector index embeds (journal E131–E133).

Paragraphs stay under their markdown heading and are packed up to CHUNK
characters; the heading goes into every chunk, so a passage keeps what it is
about, and the best chunk of an entry is the passage the answer model is shown.
A mirrored appointment is its title and time only: its notes are the invitation
text 226 mirrors share, which made them indistinguishable (E130).
"""

from __future__ import annotations

CHUNK = 1200
OVERLAP = 200


def head(item) -> str:
    kind = getattr(item.type, "value", item.type)
    return f"{item.title} ({kind}; {item.category or ''}; {', '.join(item.tags or [])})"


def _sections(notes: str) -> list[tuple[str, str]]:
    heading, out, paragraph = "", [], []
    for line in (notes or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            if paragraph:
                out.append((heading, " ".join(paragraph)))
                paragraph = []
            heading = stripped.lstrip("#").strip()
        elif not stripped:
            if paragraph:
                out.append((heading, " ".join(paragraph)))
                paragraph = []
        else:
            paragraph.append(stripped)
    if paragraph:
        out.append((heading, " ".join(paragraph)))
    return out


def chunks(item) -> list[str]:
    top = head(item)
    if item.external_source:
        when = item.due_at.strftime("%Y-%m-%d %H:%M") if item.due_at else ""
        return [f"{top} {when}".strip()]
    out: list[str] = []
    current: list[str] = []
    current_heading: str | None = None

    def flush() -> None:
        if current:
            out.append(f"{top}\n{current_heading or ''}\n" + "\n".join(current))

    for heading, paragraph in _sections(item.notes):
        pieces = [paragraph[i:i + CHUNK] for i in range(0, len(paragraph), CHUNK - OVERLAP)] or [""]
        for piece in pieces:
            if current and (heading != current_heading or sum(map(len, current)) + len(piece) > CHUNK):
                flush()
                current = []
            current_heading = heading
            current.append(piece)
    flush()
    return out or [top]
