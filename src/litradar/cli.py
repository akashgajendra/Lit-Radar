"""The `lit` command."""

import textwrap
import time
from datetime import datetime

import psycopg
import typer

from litradar.config import LitError

app = typer.Typer(no_args_is_help=True, help="litradar: your paper library",
                  pretty_exceptions_show_locals=False)   # never print keys in a traceback


def _quote(quote: str, verified: bool, where: str) -> None:
    typer.echo(f'  {"✓" if verified else "✗"} {where} "{textwrap.shorten(quote, 160)}"')


@app.command()
def add(refs: list[str]) -> None:
    """Add papers by arXiv ID or URL, with full text (free)."""
    from litradar.ingest import add as add_paper

    for ref in refs:
        typer.echo(f"added {add_paper(ref)}")


@app.command()
def ingest() -> None:
    """Fetch abstracts of new arXiv papers since the last run (free)."""
    from litradar.ingest import ingest as run_ingest

    typer.echo(f"{run_ingest()} new papers")


@app.command()
def daily(limit: int | None = None, days: float | None = None, preview: bool = False) -> None:
    """Add the best new papers and summarise them; --preview only lists them (free)."""
    from litradar import profile
    from litradar.db import connect
    from litradar.ingest import add as add_paper, pick
    from litradar.summary import summarize as summarize_paper

    for wait in (0,) if preview else (0, 300, 900):      # after waking, Wi-Fi or Docker may lag
        time.sleep(wait)
        try:
            ranked = pick(days)
            if limit is None:
                with connect() as conn:
                    limit = profile.load(conn)["daily_papers"]
            break
        except (LitError, psycopg.OperationalError) as e:
            error = e
            typer.echo(f"{datetime.now():%Y-%m-%d %H:%M}  could not pick papers: {e}", err=True)
    else:
        raise error
    if preview:
        for score, p in ranked[:limit]:
            typer.echo(f"{score:.3f}  {p.published_at:%b %d}  {p.id}  {p.title}")
        typer.echo(f"top {min(limit, len(ranked))} of {len(ranked)} new papers; nothing saved")
        return
    added = 0
    for score, p in ranked[:limit + 5]:                  # a few spares for papers that fail
        if added == limit:
            break
        try:
            add_paper(p.id)
        except psycopg.OperationalError:
            raise
        except Exception as e:                           # one bad PDF must not stop the rest
            typer.echo(f"skipped {p.id}: {e}", err=True)
        else:
            added += 1
            typer.echo(f"added {p.id}  {score:.3f}  {p.title}")
    typer.echo(f"{datetime.now():%Y-%m-%d %H:%M}  added {added} of {len(ranked)} new papers")
    if ranked and limit and not added:
        raise LitError("no paper could be added")
    with connect() as conn:                              # includes any an earlier run didn't get to
        todo = [r["id"] for r in conn.execute(
            "SELECT id FROM papers p WHERE summary IS NULL"
            " AND EXISTS (SELECT 1 FROM paper_pages WHERE paper_id = p.id) ORDER BY score DESC")]
    for pid in todo:
        try:
            summarize_paper(pid)
            typer.echo(f"{datetime.now():%Y-%m-%d %H:%M}  summarised {pid}")
        except Exception as e:                           # the paper is saved either way
            typer.echo(f"no summary for {pid}: {e}", err=True)


@app.command()
def search(query: str, paper: str | None = None) -> None:
    """Find passages about a topic or question (free)."""
    from litradar.search import search as find

    hits = find(query, paper_id=paper)
    for h in hits:
        typer.secho(f"{h['similarity']:.2f}  {h['title']} ({h['paper_id']}, "
                    f"{'p.%d' % h['page'] if h['page'] else 'abstract'})", bold=True)
        typer.echo(textwrap.indent(textwrap.shorten(h["content"].split("\n", 1)[1], 300), "    "))
    if not hits:
        typer.echo("Nothing relevant in your papers.")


@app.command()
def ask(question: str, paper: str | None = None) -> None:
    """(paid, ~$0.03) Answer a question from your papers, with checked quotes."""
    from litradar.ask import ask as answer

    a = answer(question, paper_id=paper)
    typer.echo(a["answer"] + "\n")
    for c in a["citations"]:
        _quote(c["quote"], c["verified"], f"[{c['source']}] {c['paper_id']} p.{c['page'] or '-'}")


@app.command()
def summarize(paper_id: str, redo: bool = False) -> None:
    """Summarise a paper with the local model and save it (free, takes minutes)."""
    from litradar.arxiv import paper_id as full_id
    from litradar.summary import summarize as write

    s = write(full_id(paper_id), redo=redo)
    for key in ("takeaway", "problem", "approach", "why_it_matters", "limitations"):
        typer.secho(key.replace("_", " ").capitalize(), bold=True)
        typer.echo(textwrap.fill(s[key], 100) + "\n")
    typer.secho("Key results", bold=True)
    for r in s["results"]:
        typer.echo(textwrap.fill(f"- {r['result']}", 100))
        _quote(r["quote"], r["verified"], f"p.{r['page'] or '-'}")
    typer.secho("\nHow to recreate it", bold=True)
    for area, facts in s["recreate"].items():
        for r in facts:
            typer.echo(textwrap.fill(f"- {area} ({r['whose']}): {r['detail']}", 100))
            _quote(r["quote"], r["verified"], f"p.{r['page'] or '-'}")
    for c in s["conflicts"]:
        typer.echo(textwrap.fill(f"! conflict: {c['detail']}", 100))
        _quote(f"{c['quote']} / {c['other_quote']}", c["verified"], f"p.{c['page'] or '-'}")
    for m in s["missing"]:
        typer.echo(textwrap.fill(f"? not found: {m}", 100))


@app.command()
def serve(port: int = 8000) -> None:
    """Open the web pages on http://localhost:8000."""
    import uvicorn

    uvicorn.run("litradar.web:app", port=port)


def run() -> None:
    try:
        app()
    except LitError as e:
        raise SystemExit(f"error: {e}") from None
    except psycopg.OperationalError as e:
        raise SystemExit(f"error: cannot reach the database (docker compose up -d): {e}") from None
