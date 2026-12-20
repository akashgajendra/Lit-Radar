"""Getting papers into the database: arXiv -> PDF -> pages -> chunks -> embeddings."""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymupdf
from pgvector import Vector
from psycopg.types.json import Jsonb

from litradar import arxiv, models
from litradar.chunking import chunk_pages
from litradar.config import LitError, settings
from litradar.db import connect


def parse_pdf(pdf: bytes) -> list[str]:
    """One string per page; paragraphs separated by blank lines."""
    pages = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for page in doc:
            paras = []
            for block in page.get_text("blocks", sort=True):
                if block[6] == 0:                                        # text, not image
                    text = re.sub(r"(\w)-\n(\w)", r"\1\2", block[4])     # re-join hyphenated words
                    paras.append(" ".join(text.split()))
            pages.append("\n\n".join(p for p in paras if p))
    if not any(pages):
        raise LitError("the PDF has no extractable text (scanned?)")
    return pages


def pdf_path(paper_id: str) -> Path:
    return settings().pdf_dir / f"{arxiv.paper_id(paper_id).removeprefix('arxiv:')}.pdf"


def _save(conn, p: arxiv.Paper) -> None:
    conn.execute(
        "INSERT INTO papers (id, title, abstract, authors, published_at, url, pdf_url)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (id) DO UPDATE SET title = EXCLUDED.title, abstract = EXCLUDED.abstract",
        (p.id, p.title, p.abstract, Jsonb(p.authors), p.published_at, p.url, p.pdf_url),
    )


def _save_chunks(conn, rows: list[tuple[str, int | None, str]]) -> None:
    """rows: (paper_id, page or None for the abstract, text)"""
    vecs = models.embed([text for _, _, text in rows])
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO chunks (paper_id, page, content, embedding) VALUES (%s, %s, %s, %s)",
            [(*row, Vector(v)) for row, v in zip(rows, vecs, strict=True)],
        )


def _abstract_row(p: arxiv.Paper) -> tuple[str, None, str]:
    return p.id, None, f"[{p.title} | abstract]\n{p.abstract}"


def _score(conn) -> None:
    """Score every paper by how close its abstract is to profile.md."""
    profile = Path(__file__).with_name("profile.md").read_text()
    conn.execute(
        "UPDATE papers p SET score = 1 - (c.embedding <=> %s) FROM chunks c"
        " WHERE c.paper_id = p.id AND c.page IS NULL",
        (Vector(models.embed([profile], query=True)[0]),),
    )


def add(ref: str) -> str:
    """Add one paper with its full text, or re-index it if it's already there."""
    p = arxiv.fetch(arxiv.paper_id(ref))
    pdf = arxiv.download_pdf(p.pdf_url)
    pages = parse_pdf(pdf)
    path = pdf_path(p.id)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(pdf)
    with connect() as conn:
        _save(conn, p)
        conn.execute("DELETE FROM paper_pages WHERE paper_id = %s", (p.id,))
        conn.execute("DELETE FROM chunks WHERE paper_id = %s", (p.id,))
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO paper_pages VALUES (%s, %s, %s)",
                            [(p.id, n, text) for n, text in enumerate(pages, 1)])
        _save_chunks(conn, [_abstract_row(p),
                            *((p.id, c.page, c.content) for c in chunk_pages(pages, title=p.title))])
        _score(conn)
    return p.id


def last_ingest() -> datetime | None:
    with connect() as conn:
        return conn.execute("SELECT max(window_to) AS t FROM ingests").fetchone()["t"]


def ingest() -> int:
    """Store the abstracts of papers posted since the last run. Returns how many are new."""
    s = settings()
    now = datetime.now(timezone.utc)
    since = last_ingest() or now - timedelta(days=s.ingest_every_days)
    found = arxiv.fetch_recent(s.arxiv_categories, since, s.ingest_limit)
    with connect() as conn:
        known = {r["id"] for r in conn.execute(
            "SELECT id FROM papers WHERE id = ANY(%s)", ([p.id for p in found],))}
        new = list({p.id: p for p in found if p.id not in known}.values())
        if new:
            for p in new:
                _save(conn, p)
            _save_chunks(conn, [_abstract_row(p) for p in new])
            _score(conn)
        if len(found) < s.ingest_limit:
            conn.execute("INSERT INTO ingests VALUES (%s)", (now,))
    if len(found) >= s.ingest_limit:     # older papers were cut off: next run covers them again
        raise LitError(f"saved {len(new)} new papers but hit INGEST_LIMIT={s.ingest_limit}; raise it")
    return len(new)
