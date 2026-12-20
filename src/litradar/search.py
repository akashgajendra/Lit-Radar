"""Find the passages closest in meaning to a question. Free."""

from pgvector import Vector

from litradar import models
from litradar.config import settings
from litradar.db import connect


def search(query: str, *, paper_id: str | None = None, n: int = 8, per_paper: int = 3) -> list[dict]:
    """Best `n` passages, at most `per_paper` from one paper (unless you pick the paper)."""
    vec = Vector(models.embed([query], query=True)[0])
    with connect() as conn:
        return conn.execute(
            """
            SELECT * FROM (
                SELECT c.paper_id, p.title, c.page, c.content, 1 - (c.embedding <=> %(q)s) AS similarity,
                       row_number() OVER (PARTITION BY c.paper_id ORDER BY c.embedding <=> %(q)s) AS rank
                FROM chunks c JOIN papers p ON p.id = c.paper_id
                WHERE %(paper)s::text IS NULL OR c.paper_id = %(paper)s
            ) best
            WHERE similarity >= %(floor)s AND rank <= %(per_paper)s
            ORDER BY similarity DESC LIMIT %(n)s
            """,
            {"q": vec, "paper": paper_id, "floor": settings().sim_floor, "n": n,
             "per_paper": n if paper_id else per_paper},
        ).fetchall()
