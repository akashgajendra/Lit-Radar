"""The web pages: library, paper (with the PDF), search and ask."""

from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from litradar.ask import ask
from litradar.config import LitError
from litradar.db import connect, get_paper
from litradar.ingest import add, pdf_path
from litradar.search import search

app = FastAPI(title="litradar", default_response_class=HTMLResponse)
templates = Jinja2Templates(Path(__file__).with_name("templates"))


@app.exception_handler(LitError)
def expected_error(request: Request, e: LitError):
    return PlainTextResponse(f"error: {e}", status_code=502)


@app.get("/")
def library(request: Request):
    with connect() as conn:
        papers = conn.execute(
            "SELECT id, title, published_at, score, summary->>'takeaway' AS takeaway,"
            " EXISTS (SELECT 1 FROM paper_pages g WHERE g.paper_id = p.id) AS has_text"
            " FROM papers p ORDER BY score DESC NULLS LAST LIMIT 200"
        ).fetchall()
        row = conn.execute("SELECT (SELECT count(*) FROM papers) AS total,"
                           " (SELECT coalesce(sum(cost_usd), 0) FROM llm_calls) AS spent").fetchone()
    return templates.TemplateResponse(request, "library.html", {"papers": papers, **row})


@app.get("/paper")
def paper(request: Request, id: str, page: int = 1):
    p = get_paper(id)
    if p is None:
        raise HTTPException(404, "no such paper")
    return templates.TemplateResponse(request, "paper.html", {
        "p": p, "page": page, "has_pdf": pdf_path(p["id"]).exists()})


@app.get("/pdf")
def pdf(id: str):
    path = pdf_path(id)
    if not path.exists():
        raise HTTPException(404, "no PDF saved for this paper")
    return FileResponse(path, media_type="application/pdf")


@app.post("/add")
def add_page(ref: str = Form()):
    return RedirectResponse(f"/paper?id={add(ref)}", status_code=303)


@app.get("/search")
def search_page(request: Request, q: str = ""):
    hits = search(q) if q.strip() else None
    return templates.TemplateResponse(request, "search.html", {"q": q, "hits": hits})


@app.post("/ask")
def ask_page(request: Request, q: str = Form()):
    return templates.TemplateResponse(request, "search.html", {"q": q, "a": ask(q), "hits": None})
