"""What you want to read: your interests and where to look for papers. Edited on the Profile page.

Until it is first saved there, profile.md and the defaults in config.py are used.
"""

import math
import re
from pathlib import Path

from pgvector import Vector

from litradar import models
from litradar.config import LitError, settings

MAX_INTERESTS = 2000      # characters; the embedding model ignores text past ~512 tokens
MAX_PAPERS = 50
MAX_DAYS = 14


def load(conn) -> dict:
    """interests, categories, daily_papers, lookback_days"""
    saved = conn.execute("SELECT interests, categories, daily_papers, lookback_days FROM profile").fetchone()
    s = settings()
    return saved or {
        "interests": " ".join(Path(__file__).with_name("profile.md").read_text().split()),
        "categories": s.arxiv_categories,
        "daily_papers": s.daily_papers,
        "lookback_days": s.daily_lookback_days,
    }


def save(conn, interests: str, categories: list[str], daily_papers: int, lookback_days: float) -> None:
    """Check and store the profile, then re-score every paper against it."""
    interests = interests.replace("\r\n", "\n").strip()
    categories = list(dict.fromkeys(categories))
    if not interests:
        raise LitError("Describe your interests; papers are matched against them.")
    if len(interests) > MAX_INTERESTS:
        raise LitError(f"Keep your interests under {MAX_INTERESTS} characters.")
    if not categories:
        raise LitError("Choose at least one arXiv category.")
    for c in categories:
        if not re.fullmatch(r"[a-z]+(-[a-z]+)?(\.[A-Za-z]+(-[a-z]+)*)?", c):
            raise LitError(f"{c!r} is not an arXiv category. They look like cs.LG or q-bio.BM.")
    if not 1 <= daily_papers <= MAX_PAPERS:
        raise LitError(f"Papers per night must be from 1 to {MAX_PAPERS}.")
    if not (math.isfinite(lookback_days) and 1 <= lookback_days <= MAX_DAYS):
        raise LitError(f"Days to look back must be from 1 to {MAX_DAYS}.")
    conn.execute(
        "INSERT INTO profile (interests, categories, daily_papers, lookback_days) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (id) DO UPDATE SET interests = EXCLUDED.interests, categories = EXCLUDED.categories,"
        " daily_papers = EXCLUDED.daily_papers, lookback_days = EXCLUDED.lookback_days",
        (interests, categories, daily_papers, lookback_days),
    )
    score(conn)


def vector(conn) -> list[float]:
    return models.embed([load(conn)["interests"]], query=True)[0]


def score(conn) -> None:
    """Score every paper by how close its abstract is to your interests."""
    conn.execute(
        "UPDATE papers p SET score = 1 - (c.embedding <=> %s) FROM chunks c"
        " WHERE c.paper_id = p.id AND c.page IS NULL",
        (Vector(vector(conn)),),
    )
