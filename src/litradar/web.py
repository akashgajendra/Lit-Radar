"""The web pages: library, paper (with the PDF), search, ask, profile and schedule."""

from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as AnyHTTPException      # also covers unknown URLs

from litradar import profile, schedule
from litradar.ask import answer, ask
from litradar.config import LitError, settings
from litradar.db import connect, get_paper
from litradar.ingest import add, pdf_path
from litradar.search import search

app = FastAPI(title="litradar", default_response_class=HTMLResponse)
templates = Jinja2Templates(Path(__file__).with_name("templates"))


@app.exception_handler(LitError)
def expected_error(request: Request, e: LitError):
    return _error(request, str(e), 502)


@app.exception_handler(AnyHTTPException)
def http_error(request: Request, e: AnyHTTPException):
    return _error(request, str(e.detail), e.status_code)


def _error(request: Request, message: str, status: int):
    return templates.TemplateResponse(request, "error.html", {"message": message, "status": status},
                                      status_code=status)


@app.get("/")
def library(request: Request):
    with connect() as conn:
        papers = conn.execute(
            "SELECT id, title, abstract, authors, published_at, score, summary->>'takeaway' AS takeaway,"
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
    return templates.TemplateResponse(request, "search.html", {
        "q": q, "hits": hits, "read": settings().answer_passages})


@app.get("/answer")
def answer_text(q: str):
    """The free answer for a search, streamed. An error arrives as a last part starting with a NUL."""
    hits = search(q)[:settings().answer_passages]

    async def text():
        try:
            async for part in answer(q, hits):
                yield part
        except LitError as e:
            yield f"\0{e}"

    return StreamingResponse(text() if hits else iter(()), media_type="text/plain; charset=utf-8")


@app.post("/ask")
def ask_page(request: Request, q: str = Form()):
    return templates.TemplateResponse(request, "search.html", {"q": q, "a": ask(q), "hits": None})


@app.get("/profile")
def profile_page(request: Request, saved: bool = False):
    return templates.TemplateResponse(request, "profile.html", {"text": profile.FILE.read_text(), "saved": saved})


@app.post("/profile")
def save_profile(request: Request, text: str = Form("")):
    try:
        profile.save(text)
    except LitError as e:                # show the editor again with what was typed
        return templates.TemplateResponse(request, "profile.html", {"text": text, "error": str(e)}, status_code=400)
    return RedirectResponse("/profile?saved=true", status_code=303)


def _schedule_page(request: Request, typed: dict | None = None, *, saved=False, error="", status=200):
    now = schedule.load()
    return templates.TemplateResponse(request, "schedule.html", {
        "now": now, "s": typed or now, "saved": saved, "error": error, "max_papers": schedule.MAX_PAPERS,
    }, status_code=status)


@app.get("/schedule")
def schedule_page(request: Request, saved: bool = False):
    return _schedule_page(request, saved=saved)


@app.post("/schedule")
def save_schedule(request: Request, on: bool = Form(False), time: str = Form(""), papers: int = Form()):
    try:
        schedule.save(on, time, papers)
    except LitError as e:                # show the form again with what was typed
        return _schedule_page(request, {"on": on, "time": time, "papers": papers}, error=str(e), status=400)
    return RedirectResponse("/schedule?saved=true", status_code=303)
