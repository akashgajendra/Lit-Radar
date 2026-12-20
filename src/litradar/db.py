"""Postgres connection. The first one in each process creates any missing tables."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from litradar.config import settings


@lru_cache
def _create_tables() -> None:
    with psycopg.connect(settings().database_url) as conn:
        conn.execute(Path(__file__).with_name("schema.sql").read_text())


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    """Commits on success, rolls back on error."""
    _create_tables()
    with psycopg.connect(settings().database_url, row_factory=dict_row) as conn:
        register_vector(conn)
        yield conn


def get_paper(paper_id: str) -> dict | None:
    """The paper row plus its page texts in `pages` (empty if only the abstract is stored)."""
    with connect() as conn:
        paper = conn.execute("SELECT * FROM papers WHERE id = %s", (paper_id,)).fetchone()
        if paper:
            paper["pages"] = [r["text"] for r in conn.execute(
                "SELECT text FROM paper_pages WHERE paper_id = %s ORDER BY page", (paper_id,)
            )]
        return paper
