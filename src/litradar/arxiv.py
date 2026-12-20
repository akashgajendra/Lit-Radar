"""arXiv's free public API. It asks for at most one request every 3 seconds."""

import re
import time
from dataclasses import dataclass
from datetime import datetime

import feedparser
import httpx

from litradar.config import LitError

API = "https://export.arxiv.org/api/query"
_last_request = 0.0


@dataclass
class Paper:
    id: str                 # without version: 'arxiv:2306.15006'
    title: str
    abstract: str
    authors: list[str]
    published_at: datetime
    url: str
    pdf_url: str


def paper_id(ref: str) -> str:
    """'2306.15006', 'arxiv:2306.15006v2' or an arxiv.org URL -> 'arxiv:2306.15006'."""
    m = re.fullmatch(
        r"(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/|arxiv:)?(\d{4}\.\d{4,5})(v\d+)?(\.pdf)?",
        ref.strip(), re.I,
    )
    if not m:
        raise LitError(f"not an arXiv ID or URL: {ref!r}")
    return f"arxiv:{m.group(1)}"


def _get(url: str, params: dict | None = None) -> httpx.Response:
    try:
        resp = httpx.get(url, params=params, timeout=120, follow_redirects=True,
                         headers={"User-Agent": "litradar/0.1 (personal research tool)"})
    except httpx.HTTPError as e:
        raise LitError(f"cannot reach arXiv: {e}") from e
    if resp.status_code != 200:
        raise LitError(f"arXiv returned HTTP {resp.status_code} for {url}")
    return resp


def parse_feed(text: str) -> list[Paper]:
    papers = []
    for e in feedparser.parse(text).entries:
        if "/abs/" not in e.get("id", ""):      # arXiv reports errors as entries
            continue
        key = re.sub(r"v\d+$", "", e.id.rsplit("/abs/", 1)[-1])
        papers.append(Paper(
            id=f"arxiv:{key}",
            title=" ".join(e.title.split()),
            abstract=" ".join(e.summary.split()),
            authors=[a.name for a in e.get("authors", [])],
            published_at=datetime.fromisoformat(e.published),
            url=f"https://arxiv.org/abs/{key}",
            pdf_url=f"https://arxiv.org/pdf/{key}",
        ))
    return papers


def _query(params: dict) -> list[Paper]:
    global _last_request
    time.sleep(max(0.0, 3 - (time.monotonic() - _last_request)))
    resp = _get(API, params)
    _last_request = time.monotonic()
    return parse_feed(resp.text)


def fetch(pid: str) -> Paper:
    papers = _query({"id_list": pid.removeprefix("arxiv:")})
    if not papers:
        raise LitError(f"arXiv has no paper {pid}")
    return papers[0]


def fetch_recent(categories: list[str], since: datetime, limit: int) -> list[Paper]:
    """Papers submitted after `since`, newest first."""
    cats = " OR ".join(f"cat:{c}" for c in categories)
    query = f"({cats}) AND submittedDate:[{since:%Y%m%d%H%M} TO 299912312359]"
    out: list[Paper] = []
    while len(out) < limit:
        page = _query({"search_query": query, "start": len(out), "max_results": min(limit, 100),
                       "sortBy": "submittedDate", "sortOrder": "descending"})
        if not page:
            break
        out += page
    return out[:limit]


def download_pdf(url: str) -> bytes:
    data = _get(url).content
    if not data.startswith(b"%PDF"):
        raise LitError(f"not a PDF: {url}")
    return data
