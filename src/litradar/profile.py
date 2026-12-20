"""profile.md: your interests. Sets the match score and "why it matters to you"."""

from pathlib import Path

from pgvector import Vector

from litradar import models
from litradar.config import LitError
from litradar.db import connect

FILE = Path(__file__).with_name("profile.md")


def save(text: str) -> None:
    """Write profile.md and re-score the library against it."""
    text = text.replace("\r\n", "\n").strip() + "\n"
    if not text.strip():
        raise LitError("profile.md can't be empty; papers are matched against it.")
    with connect() as conn:
        score(conn, text)
        FILE.write_text(text)        # last, so a failure above leaves the file and the scores as they were


def score(conn, text: str | None = None) -> None:
    """Score every paper by how close its abstract is to profile.md."""
    conn.execute(
        "UPDATE papers p SET score = 1 - (c.embedding <=> %s) FROM chunks c"
        " WHERE c.paper_id = p.id AND c.page IS NULL",
        (Vector(models.embed([text or FILE.read_text()], query=True)[0]),),
    )
