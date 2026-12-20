"""Split a paper into searchable chunks: paragraph -> sentence -> words, ~500 tokens, ~70 overlap.

Every chunk is prefixed with `[title | page N]` so it carries its context into the embedding
and into the prompt.
"""

import re
from dataclasses import dataclass

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])")


def count_tokens(text: str) -> int:
    """Approximate token count (~1.3 tokens per word). Good enough for sizing chunks."""
    return max(1, round(len(text.split()) * 1.3)) if text.strip() else 0


@dataclass
class Chunk:
    page: int
    content: str
    tokens: int


@dataclass
class _Unit:
    page: int
    text: str
    tokens: int


def _split_words(text: str, max_tokens: int) -> list[str]:
    words = text.split()
    step = max(1, int(max_tokens / 1.3))
    return [" ".join(words[i : i + step]) for i in range(0, len(words), step)]


def _units(pages: list[str], max_tokens: int) -> list[_Unit]:
    """Break pages into pieces no larger than max_tokens, preferring natural boundaries."""
    units: list[_Unit] = []
    for page_no, text in enumerate(pages, start=1):
        for para in (p.strip() for p in text.split("\n\n")):
            if not para:
                continue
            if count_tokens(para) <= max_tokens:
                units.append(_Unit(page_no, para, count_tokens(para)))
                continue
            for sent in _SENTENCE_RE.split(para):
                pieces = [sent] if count_tokens(sent) <= max_tokens else _split_words(sent, max_tokens)
                units.extend(_Unit(page_no, p, count_tokens(p)) for p in pieces if p.strip())
    return units


def _overlap_tail(units: list[_Unit], overlap: int) -> list[_Unit]:
    """Trailing units of the previous chunk that fit in `overlap` tokens."""
    tail: list[_Unit] = []
    total = 0
    for u in reversed(units):
        if total + u.tokens > overlap:
            break
        tail.insert(0, u)
        total += u.tokens
    if not tail and units:  # last unit too big: carry its final words instead
        last = units[-1]
        words = last.text.split()[-int(overlap / 1.3):]
        text = " ".join(words)
        tail = [_Unit(last.page, text, count_tokens(text))]
    return tail


def chunk_pages(
    pages: list[str], *, title: str, max_tokens: int = 500, overlap: int = 70,
) -> list[Chunk]:
    # +5: per-unit rounding in count_tokens can add a few tokens when units are joined
    prefix_budget = count_tokens(f"[{title} | pages 999-999]") + 5
    body_max = max(50, max_tokens - prefix_budget)
    units = _units(pages, body_max)

    groups: list[list[_Unit]] = []
    cur: list[_Unit] = []
    cur_tokens = 0
    n_new = 0                                     # units in `cur` that are not overlap
    for u in units:
        if cur and n_new and cur_tokens + u.tokens > body_max:
            groups.append(cur)
            cur = _overlap_tail(cur, overlap)
            cur_tokens = sum(x.tokens for x in cur)
            n_new = 0
        # overlap must never push a chunk over the limit: trim it from the front
        while cur and n_new == 0 and cur_tokens + u.tokens > body_max:
            cur_tokens -= cur.pop(0).tokens
        cur.append(u)
        cur_tokens += u.tokens
        n_new += 1
    if cur and n_new:
        groups.append(cur)

    chunks = []
    for group in groups:
        first, last = min(u.page for u in group), max(u.page for u in group)
        where = f"page {first}" if first == last else f"pages {first}-{last}"
        content = f"[{title} | {where}]\n" + "\n\n".join(u.text for u in group)
        chunks.append(Chunk(page=first, content=content, tokens=count_tokens(content)))
    return chunks
