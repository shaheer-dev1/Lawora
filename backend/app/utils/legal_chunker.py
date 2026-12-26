from __future__ import annotations

import re
from dataclasses import dataclass

# Matches Pakistani statutory section, constitutional article, CPC Order/Rule, or paragraph headings.
_SECTION_HEADER_RE = re.compile(
    r"^(?:"
    r"(?:Section|Sec\.?|S\.)\s+\d+[A-Za-z-]*"
    r"|(?:Article|Art\.?)\s+\d+[A-Za-z()0-9-]*"
    r"|Order\s+[IVXLC]+(?:\s*,?\s*Rules?\s+\d+(?:[-–,&\s]+\d+)*)?"
    r"|Rule\s+\d+[A-Za-z()0-9-]*"
    r"|\[\s*Page\s+\d+(?:\s*[-–]\s*\d+)?\s*\]"
    r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LegalTextChunk:
    chunk_index: int
    section_ref: str | None
    heading: str | None
    content: str
    token_count: int


def _detect_section_ref(block: str) -> tuple[str | None, str | None]:
    first_line = block.splitlines()[0].strip() if block.splitlines() else ""
    if not first_line:
        return None, None
    match = _SECTION_HEADER_RE.match(first_line)
    if not match:
        return None, None
    sec = match.group(0).strip(" []")
    rest = first_line[match.end() :].lstrip(" :.-—–").strip()
    heading = rest[:140] if rest else None
    return sec[:100], heading


def _split_oversized_text(text: str, *, max_chars: int, overlap_chars: int) -> list[str]:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return [cleaned]
    pieces: list[str] = []
    start = 0
    step_back = max(0, min(overlap_chars, max_chars // 3))
    while start < len(cleaned):
        end = min(len(cleaned), start + max_chars)
        if end < len(cleaned):
            # Prefer breaking on a sentence or whitespace boundary.
            bp = max(cleaned.rfind(". ", start + max_chars // 2, end), cleaned.rfind(" ", start + max_chars // 2, end))
            if bp > start:
                end = bp + 1
        chunk = cleaned[start:end].strip()
        if chunk:
            pieces.append(chunk)
        if end >= len(cleaned):
            break
        start = max(start + 1, end - step_back)
    return pieces


def chunk_legal_text(
    raw_text: str,
    *,
    default_section: str | None = None,
    default_heading: str | None = None,
    max_chars: int = 1100,
    overlap_chars: int = 140,
) -> list[LegalTextChunk]:
    """Split raw statutory, rule, or judgment text into section-aware RAG chunks."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", normalized) if p.strip()]
    if not paragraphs:
        return []

    # Merge tiny consecutive paragraphs under the same section up to max_chars.
    grouped_blocks: list[tuple[str | None, str | None, str]] = []
    cur_sec = default_section.strip() if default_section and default_section.strip() else None
    cur_heading = default_heading.strip() if default_heading and default_heading.strip() else None
    cur_buf: list[str] = []

    def _flush() -> None:
        if not cur_buf:
            return
        joined = "\n\n".join(cur_buf).strip()
        if joined:
            grouped_blocks.append((cur_sec, cur_heading, joined))
        cur_buf.clear()

    for para in paragraphs:
        detected_sec, detected_heading = _detect_section_ref(para)
        if detected_sec is not None:
            _flush()
            cur_sec = detected_sec
            cur_heading = detected_heading or cur_heading
            cur_buf.append(para)
            continue

        prospective_len = sum(len(x) + 2 for x in cur_buf) + len(para)
        if cur_buf and prospective_len > max_chars:
            _flush()
        cur_buf.append(para)

    _flush()

    chunks: list[LegalTextChunk] = []
    idx = 0
    for sec, heading, block in grouped_blocks:
        for piece in _split_oversized_text(
            block, max_chars=max_chars, overlap_chars=overlap_chars
        ):
            chunks.append(
                LegalTextChunk(
                    chunk_index=idx,
                    section_ref=sec,
                    heading=heading,
                    content=piece,
                    token_count=max(1, len(piece) // 4),
                )
            )
            idx += 1
    return chunks
