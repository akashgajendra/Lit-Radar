"""Answer a question from the stored papers.

ask()     paid: search -> one Claude call -> check the quotes
answer()  free: the local model answers from passages a search already found
"""

from collections.abc import AsyncIterator

from litradar import models
from litradar.quotes import find_quote
from litradar.search import search

SYSTEM = """You answer questions about scientific papers using only the numbered sources provided.

Rules:
- Use only information in the sources. Do not use outside knowledge, even if you know the paper.
- Write plain text, no markdown. Cite inline with labels like [S1] or [S2][S4] after each claim.
- For every source you cite, add a citation whose `quote` is copied word for word from that
  source: one contiguous span of 5-40 words, no ellipses, no paraphrase.
- If the sources do not contain enough to answer, say what is missing; don't guess.
- Be concise and specific: methods, datasets, numbers. Name papers by title when comparing them."""

LOCAL_SYSTEM = """You answer questions using only the numbered passages from scientific papers.
- Use only facts stated in the passages, never outside knowledge.
- Put the label of the passage after each claim, like [S1] or [S2][S3].
- Answer in 2 to 5 plain sentences, no markdown. Start with the direct answer.
- Say which paper a fact is about when passages come from different papers.
- If given a topic instead of a question, say what the passages report about it.
- If the passages don't answer the question, say so in one sentence and stop."""

SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"source": {"type": "string"}, "quote": {"type": "string"}},
                "required": ["source", "quote"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["answer", "citations"],
    "additionalProperties": False,
}


def ask(question: str, *, paper_id: str | None = None) -> dict:
    """{'answer': str, 'citations': [{source, quote, verified, paper_id, page}]}"""
    hits = {f"S{i}": h for i, h in enumerate(search(question, paper_id=paper_id), 1)}
    if not hits:
        return {"answer": "Nothing in your papers is relevant enough to answer this.", "citations": []}
    sources = "\n\n".join(f'<source label="{k}">\n{h["content"]}\n</source>' for k, h in hits.items())
    result = models.claude(f"<sources>\n{sources}\n</sources>\n\nQuestion: {question}",
                           system=SYSTEM, schema=SCHEMA, purpose="answer")
    for c in result["citations"]:
        c["source"] = c["source"].strip("[] ")
        hit = hits.get(c["source"])
        c["verified"] = hit is not None and find_quote(c["quote"], [hit["content"]]) is not None
        c["paper_id"], c["page"] = (hit["paper_id"], hit["page"]) if hit else (None, None)
    return result


def answer(question: str, hits: list[dict]) -> AsyncIterator[str]:
    """The local model's answer, word by word. [S1] is the first of `hits`."""
    passages = "\n\n".join(f"[S{i}] {h['content']}" for i, h in enumerate(hits, 1))
    return models.local_stream(f"{passages}\n\nQuestion: {question}", system=LOCAL_SYSTEM, purpose="search answer")
