"""Summarise one paper with the local model and save the result on the paper row.

A saved summary is returned as is; the model only runs again with redo=True.
"""

import re

from psycopg.types.json import Jsonb

from litradar import models, profile, prompts
from litradar.config import settings
from litradar.db import connect, get_paper
from litradar.ingest import add
from litradar.quotes import find_quote
from litradar.search import search

# Searches that find the setup passages for the recreate prompt, one per area
AREAS = {
    "data": "training data sources, dataset size, preprocessing, train test split",
    "model": "model architecture, number of layers, parameters, tokenizer, vocabulary size",
    "training": "optimizer, learning rate, batch size, training steps, warmup, weight decay, fine-tuning",
    "evaluation": "evaluation metrics, benchmark tasks, baselines, evaluation protocol",
    "compute": "GPU hardware, training time, memory, software libraries used",
    "code": "code, data and pre-trained model availability, github",
}

_STR = {"type": "string"}


def _object(**fields: dict) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields)}


def _list(item: dict, at_least: int, at_most: int) -> dict:
    return {"type": "array", "items": item, "minItems": at_least, "maxItems": at_most}


_CONFLICTS = _list(_object(detail=_STR, quote=_STR, other_quote=_STR), 0, 4)
SUMMARY_SCHEMA = _object(
    takeaway=_STR, problem=_STR, approach=_STR, results=_list(_object(result=_STR, quote=_STR), 3, 5),
    why_it_matters=_STR, limitations=_STR, conflicts=_CONFLICTS,
)
RECREATE_SCHEMA = _object(
    **{area: _list(_object(detail=_STR, whose=_STR, quote=_STR), 0, 8) for area in AREAS},
    conflicts=_CONFLICTS, missing=_list(_STR, 0, 8),
)


def without_references(pages: list[str]) -> list[str]:
    """Blank out the reference list but keep the appendix. Page numbers stay the same."""
    out, skipping, has_appendix = [], False, False
    for text in pages:
        kept = []
        for line in text.split("\n"):
            if re.fullmatch(r"\s*(\d+\.?\s*)?references\s*", line, re.I):
                skipping = True
            elif skipping and re.fullmatch(
                r"\s*((?i:appendix|supplementary)\b.*|A\.?\s+[A-Z][A-Za-z ]{3,60})", line
            ):
                skipping, has_appendix = False, True
            if not skipping:
                kept.append(line)
        out.append("\n".join(kept))
    # no appendix heading recognised: keep everything rather than risk dropping one
    return pages if skipping and not has_appendix else out


def recreate_pages(paper_id: str, pages: list[str]) -> list[str]:
    """Page 1, every page with a table or an availability statement, and the setup passages' pages."""
    keep = {1}
    for n, text in enumerate(pages, 1):
        if re.search(r"^\s*(Supplementary |Extended Data )?Table\s+\w+\s*[:.|]|\b(data|code) availability\b",
                     text, re.I | re.M):
            keep.add(n)
    for query in AREAS.values():
        keep.update(hit["page"] or 1 for hit in search(query, paper_id=paper_id, n=3))
    return [pages[n - 1] for n in sorted(keep)]


def summarize(paper_id: str, *, redo: bool = False) -> dict:
    paper = get_paper(paper_id)
    if paper and paper["summary"] and not redo:
        return paper["summary"]
    if not paper or not paper["pages"]:
        add(paper_id)
        paper = get_paper(paper_id)

    pages = without_references(paper["pages"])
    limit = settings().summary_max_chars
    full, setup = "\n\n".join(pages), "\n\n".join(recreate_pages(paper_id, pages))
    with connect() as conn:
        interests = profile.load(conn)["interests"]
    summary = models.local_model(
        f"<profile.md>\n{interests}\n</profile.md>\n\n<paper title=\"{paper['title']}\">\n{full[:limit]}\n</paper>\n\n"
        + prompts.SUMMARY + prompts.FORMAT,
        system=prompts.SHARED, schema=SUMMARY_SCHEMA, purpose="summary",
    )
    recreate = models.local_model(
        f"<paper title=\"{paper['title']}\">\n{setup[:limit]}\n</paper>\n\n" + prompts.RECREATE + prompts.FORMAT,
        system=prompts.SHARED, schema=RECREATE_SCHEMA, purpose="recreate",
    )
    summary["missing"] = recreate.pop("missing")
    summary["conflicts"] += recreate.pop("conflicts")
    summary["recreate"] = recreate
    summary["cut"] = max(len(full), len(setup)) > limit     # shown on the page: facts may be missed
    for fact in [*summary["results"], *summary["conflicts"], *(f for facts in recreate.values() for f in facts)]:
        i = find_quote(fact["quote"], paper["pages"])
        fact["verified"], fact["page"] = i is not None, None if i is None else i + 1
    for c in summary["conflicts"]:
        c["verified"] = c["verified"] and find_quote(c["other_quote"], paper["pages"]) is not None
    summary["model"] = settings().summary_model
    with connect() as conn:
        conn.execute("UPDATE papers SET summary = %s WHERE id = %s", (Jsonb(summary), paper_id))
    return summary
