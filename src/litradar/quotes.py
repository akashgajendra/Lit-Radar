"""Check that a quote a model gave really appears in the text."""

import re

from rapidfuzz import fuzz

from litradar.config import settings


def _normalize(text: str) -> str:
    text = re.sub(r"[‘’]", "'", text.lower())
    text = re.sub(r"[“”]", '"', text)
    text = re.sub(r"[‐-―]", "-", text)
    text = re.sub(r"\([^()]*\b(?:19|20)\d\d[a-z]?\)", " ", text)      # (Smith et al., 2020)
    return " ".join(text.split())


def find_quote(quote: str, texts: list[str]) -> int | None:
    """Index of the text containing the quote (small differences allowed), or None."""
    q = _normalize(quote).strip(" .\"'…")
    if len(q) < 8 or not texts:
        return None
    scores = [fuzz.partial_ratio(q, _normalize(t)) if len(t) >= len(q) else 0 for t in texts]
    best = max(scores)
    return scores.index(best) if best >= settings().quote_match_threshold else None
