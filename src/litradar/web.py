"""The web pages: library, paper (with the PDF), search, ask and profile."""

from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as AnyHTTPException      # also covers unknown URLs

from litradar import profile
from litradar.ask import ask
from litradar.config import LitError
from litradar.db import connect, get_paper
from litradar.ingest import add, pdf_path
from litradar.search import search

# The categories offered as checkboxes; any other can be typed in
CATEGORIES = {
    "Biology": {
        "q-bio.BM": "Biomolecules", "q-bio.GN": "Genomics", "q-bio.MN": "Molecular networks",
        "q-bio.QM": "Quantitative methods", "q-bio.NC": "Neurons and cognition",
        "q-bio.CB": "Cell behavior", "q-bio.PE": "Populations and evolution",
    },
    "AI and statistics": {
        "cs.LG": "Machine learning", "cs.AI": "Artificial intelligence", "cs.CL": "Language",
        "cs.CV": "Computer vision", "cs.MA": "Multi-agent systems", "stat.ML": "Machine learning (statistics)",
        "stat.AP": "Applied statistics",
    },
    "Software": {
        "cs.SE": "Software engineering", "cs.DB": "Databases", "cs.DC": "Distributed computing",
        "cs.IR": "Information retrieval", "cs.HC": "Human-computer interaction",
    },
}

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
    return templates.TemplateResponse(request, "search.html", {"q": q, "hits": hits})


@app.post("/ask")
def ask_page(request: Request, q: str = Form()):
    return templates.TemplateResponse(request, "search.html", {"q": q, "a": ask(q), "hits": None})


def _profile_page(request: Request, p: dict, other: str | None = None, *, saved=False, error="", status=200):
    if other is None:
        offered = {code for cats in CATEGORIES.values() for code in cats}
        other = ", ".join(c for c in p["categories"] if c not in offered)
    return templates.TemplateResponse(request, "profile.html", {
        "p": p, "other": other, "groups": CATEGORIES, "saved": saved, "error": error,
        "max_interests": profile.MAX_INTERESTS, "max_papers": profile.MAX_PAPERS, "max_days": profile.MAX_DAYS,
    }, status_code=status)


@app.get("/profile")
def profile_page(request: Request, saved: bool = False):
    with connect() as conn:
        return _profile_page(request, profile.load(conn), saved=saved)


@app.post("/profile")
def save_profile(request: Request, interests: str = Form(""), categories: list[str] = Form([]),
                 other: str = Form(""), daily_papers: int = Form(), lookback_days: float = Form()):
    p = {"interests": interests, "categories": categories + other.replace(",", " ").split(),
         "daily_papers": daily_papers, "lookback_days": lookback_days}
    try:
        with connect() as conn:
            profile.save(conn, **p)
    except LitError as e:                # show the form again with what was typed
        return _profile_page(request, p, other, error=str(e), status=400)
    return RedirectResponse("/profile?saved=true", status_code=303)
