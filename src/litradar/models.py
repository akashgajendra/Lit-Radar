"""The only file that talks to AI models. Every call is logged in llm_calls.

claude()       paid, writes cited answers
local_model()  free, Ollama, writes summaries
local_stream() free, Ollama, answers searches word by word
embed()        free, turns text into vectors for search
"""

import json
import time
from collections.abc import AsyncIterator
from functools import lru_cache
from pathlib import Path

import anthropic
import httpx

from litradar.config import LitError, settings
from litradar.db import connect

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
PRICES = {   # USD per million tokens (input, output)
    "claude-opus-5-5": (4, 20), "claude-opus-5": (5, 25), "claude-opus-4-8": (5, 25),
    "claude-sonnet-5-5": (2, 10), "claude-sonnet-5": (2, 10), "claude-haiku-5-5": (0.10, 0.50),
}


def _log(purpose: str, model: str, tokens_in: int, tokens_out: int, t0: float, cost: float | None) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO llm_calls (purpose, model, input_tokens, output_tokens, latency_ms, cost_usd)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (purpose, model, tokens_in, tokens_out, int((time.monotonic() - t0) * 1000), cost),
        )


@lru_cache
def _client() -> anthropic.Anthropic:
    key = settings().anthropic_api_key
    if key is None or not key.get_secret_value():
        raise LitError("ANTHROPIC_API_KEY is not set (add it to .env)")
    return anthropic.Anthropic(api_key=key.get_secret_value())


def claude(prompt: str, *, system: str, schema: dict, purpose: str) -> dict:
    """One JSON reply from Claude. Costs money."""
    s = settings()
    t0 = time.monotonic()
    try:
        resp = _client().beta.messages.create(
            model=s.llm_model, max_tokens=16000, system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": s.llm_effort, "format": {"type": "json_schema", "schema": schema}},
            # if a safety check declines the request, the API retries it on another model
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    except anthropic.APIError as e:
        raise LitError(f"Claude API failed: {e.message}") from e
    u = resp.usage
    price = PRICES.get(resp.model)
    cost = (u.input_tokens * price[0] + u.output_tokens * price[1]) / 1e6 if price else None
    _log(purpose, resp.model, u.input_tokens, u.output_tokens, t0, cost)
    if resp.stop_reason != "end_turn":
        raise LitError(f"Claude did not finish the answer ({resp.stop_reason})")
    return json.loads("".join(b.text for b in resp.content if b.type == "text"))


def local_model(prompt: str, *, system: str, schema: dict, purpose: str) -> dict:
    """One JSON reply from the local Ollama model. Free."""
    s = settings()
    max_output = 6000
    # Ollama silently drops text that doesn't fit num_ctx, so size it to the prompt
    num_ctx = (len(system) + len(prompt)) // 3 + max_output
    t0 = time.monotonic()
    try:
        resp = httpx.post(f"{s.ollama_url}/api/chat", timeout=3600, json={
            "model": s.summary_model, "stream": False, "think": False, "format": schema,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"num_ctx": num_ctx, "num_predict": max_output, "temperature": 0.2},
        })
    except httpx.HTTPError as e:
        raise LitError(f"Ollama request failed (is the Ollama app running?): {e}") from e
    if resp.status_code != 200:
        raise LitError(f"Ollama failed ({resp.status_code}): {resp.text[:200]}")
    r = resp.json()
    if r.get("prompt_eval_count", 0) >= num_ctx - 1:
        raise LitError("the paper did not fit in the local model's context; lower SUMMARY_MAX_CHARS")
    _log(purpose, s.summary_model, r.get("prompt_eval_count", 0), r.get("eval_count", 0), t0, 0)
    try:
        return json.loads(r["message"]["content"])
    except ValueError as e:
        raise LitError("the local model did not return complete JSON") from e


async def local_stream(prompt: str, *, system: str, purpose: str) -> AsyncIterator[str]:
    """Plain text from the local Ollama model as it is written. Closing it stops the model. Free."""
    s = settings()
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=3600) as client, client.stream("POST", f"{s.ollama_url}/api/chat", json={
            "model": s.summary_model, "stream": True, "think": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            # sized to the prompt, in steps: a changed num_ctx makes Ollama reload the model
            "options": {"num_ctx": ((len(system) + len(prompt)) // 3 // 4096 + 1) * 4096 + 1024,
                        "num_predict": 500, "temperature": 0.2},
        }) as resp:
            if resp.status_code != 200:
                raise LitError(f"Ollama failed ({resp.status_code}): {(await resp.aread()).decode()[:200]}")
            async for line in resp.aiter_lines():
                r = json.loads(line)
                if "error" in r:
                    raise LitError(f"Ollama failed: {r['error']}")
                yield r["message"]["content"]
    except httpx.HTTPError as e:
        raise LitError("The local model isn't answering. Is the Ollama app running?") from e
    _log(purpose, s.summary_model, r.get("prompt_eval_count", 0), r.get("eval_count", 0), t0, 0)


@lru_cache
def _embedder():
    from fastembed import TextEmbedding      # slow import, only needed here

    cache = Path("~/.cache/litradar/models").expanduser()
    return TextEmbedding(model_name=EMBED_MODEL, cache_dir=str(cache))   # ~70 MB, downloaded once


def embed(texts: list[str], *, query: bool = False) -> list[list[float]]:
    """bge embeds search queries and stored passages differently."""
    model = _embedder()
    return [v.tolist() for v in (model.query_embed(texts) if query else model.passage_embed(texts))]
