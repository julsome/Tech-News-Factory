"""Daily triage: Claude Haiku on Vertex AI sorts raw items into issue sections.

Each item gets a section, a player category, a 0-10 relevance score and a one-line
summary. Calls are small and synchronous for now (about 40 items each); at this
volume that costs cents a week. Vertex batch prediction can replace it later.
"""
from __future__ import annotations

import json
import os
import time
from typing import Literal

from pydantic import BaseModel, Field

SECTIONS = Literal[
    "industry_temperature", "market_moves", "modernization_gov", "dev_tools",
    "humans_in_loop", "work_smarter", "try_this_week", "skip",
]
PLAYERS = Literal["cloud", "model", "software", "integrator", "hardware", "government", "none"]

SYSTEM = """You triage news items for a weekly briefing read by a technology VP/CTO.

For every item, return:
- section: where it belongs in the briefing
  industry_temperature: hiring, layoffs, funding, sentiment, what people fear or are excited about
  market_moves: notable moves by cloud providers, model providers, software vendors, integrators, hardware makers
  modernization_gov: portfolio rationalization, legacy modernization, secure data, FedRAMP/CMMC/IL5, agency programs and awards
  dev_tools: tools and practices developers adopt or drop, and why
  humans_in_loop: review, approval and trust bottlenecks in automation
  work_smarter: tools and habits for doing more with less desk time
  try_this_week: something new a leader could try hands-on in 15 minutes
  skip: not useful for this reader
- player: the main company type involved, or none
- score: 0-10 relevance to this reader (10 = must read this week)
- summary: one plain sentence, max 30 words, saying what happened

Return exactly one result per input item, with the same id."""


class Triaged(BaseModel):
    id: str
    section: SECTIONS
    player: PLAYERS
    score: int = Field(ge=0, le=10)
    summary: str


class TriageBatch(BaseModel):
    items: list[Triaged]


CHUNK = 40


def make_client():
    from anthropic import AnthropicVertex

    # New Vertex projects start with low per-minute quotas, so back off patiently.
    return AnthropicVertex(project_id=os.environ["GCP_PROJECT"],
                           region=os.environ.get("VERTEX_REGION", "global"),
                           max_retries=8)


def _compact(item: dict, idx: str) -> dict:
    return {"id": idx, "source": item.get("source", ""), "title": item.get("title", ""),
            "summary": (item.get("summary") or "")[:300]}


def triage(items: list[dict], client=None, model: str | None = None) -> list[dict]:
    """Return items merged with their triage fields. Items Claude skipped get score 0."""
    if not items:
        return []
    client = client or make_client()
    model = model or os.environ.get("TRIAGE_MODEL", "claude-haiku-5-5")
    out: list[dict] = []
    usage = {"input": 0, "output": 0}
    pause = float(os.environ.get("TRIAGE_PAUSE_SECONDS", "0"))
    for start in range(0, len(items), CHUNK):
        if start and pause:
            time.sleep(pause)  # stay under requests-per-minute quotas
        chunk = items[start:start + CHUNK]
        payload = [_compact(it, str(start + i)) for i, it in enumerate(chunk)]
        resp = client.messages.parse(
            model=model,
            max_tokens=8000,
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": "low"},
            output_format=TriageBatch,
            messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        )
        usage["input"] += resp.usage.input_tokens
        usage["output"] += resp.usage.output_tokens
        by_id = {t.id: t for t in (resp.parsed_output.items if resp.parsed_output else [])}
        for i, it in enumerate(chunk):
            t = by_id.get(str(start + i))
            extra = t.model_dump(exclude={"id"}) if t else {"section": "skip", "player": "none",
                                                             "score": 0, "summary": ""}
            out.append({**it, **extra})
    triage.last_usage = usage
    return out
