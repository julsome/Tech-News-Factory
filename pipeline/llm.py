"""Model access behind one small interface, so the provider can change by config.

LLM_PROVIDER=claude (default): Claude on Vertex AI (Haiku for triage, Sonnet for writing)
LLM_PROVIDER=gemini: Gemini on Vertex AI (same Google bill), used while Claude quota is pending

Both expose:
  structured(system, user, schema, tier) -> (pydantic object, usage dict)
  write(system, user, tier, web_search)  -> (text, usage dict)
tier is "fast" (daily triage) or "smart" (Friday research and writing).
"""
from __future__ import annotations

import os

MODELS = {
    "claude": {"fast": "claude-haiku-5-5", "smart": "claude-sonnet-5-5"},
    "gemini": {"fast": "gemini-3.5-flash", "smart": "gemini-3.5-flash"},
}


def _model(provider: str, tier: str) -> str:
    env = {"fast": "TRIAGE_MODEL", "smart": "WRITER_MODEL"}[tier]
    return os.environ.get(env) or MODELS[provider][tier]


class ClaudeVertex:
    name = "claude"

    def __init__(self, client=None):
        if client is None:
            from anthropic import AnthropicVertex

            # New Vertex projects start with low per-minute quotas, so back off patiently.
            client = AnthropicVertex(project_id=os.environ["GCP_PROJECT"],
                                     region=os.environ.get("VERTEX_REGION", "global"), max_retries=8)
        self.client = client

    def structured(self, system, user, schema, tier="fast"):
        resp = self.client.messages.parse(
            model=_model(self.name, tier), max_tokens=8000,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": "low"}, output_format=schema,
            messages=[{"role": "user", "content": user}],
        )
        return resp.parsed_output, {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens}

    def write(self, system, user, tier="smart", web_search=False):
        kwargs = {}
        if web_search:  # Vertex offers the basic web search tool only
            kwargs["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 10}]
        with self.client.messages.stream(
            model=_model(self.name, tier), max_tokens=64000,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": "medium"},
            messages=[{"role": "user", "content": user}], **kwargs,
        ) as stream:
            msg = stream.get_final_message()
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"model declined: {getattr(msg, 'stop_details', None)}")
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        return text, {"input": msg.usage.input_tokens, "output": msg.usage.output_tokens}


class GeminiVertex:
    name = "gemini"

    def __init__(self, client=None):
        if client is None:
            from google import genai

            client = genai.Client(vertexai=True, project=os.environ["GCP_PROJECT"],
                                  location=os.environ.get("VERTEX_REGION", "global"))
        self.client = client

    @staticmethod
    def _usage(resp):
        u = getattr(resp, "usage_metadata", None)
        return {"input": getattr(u, "prompt_token_count", 0) or 0,
                "output": getattr(u, "candidates_token_count", 0) or 0}

    def structured(self, system, user, schema, tier="fast"):
        from google.genai import types

        resp = self.client.models.generate_content(
            model=_model(self.name, tier), contents=user,
            config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=16000,
                                               response_mime_type="application/json",
                                               response_schema=schema),
        )
        parsed = resp.parsed if resp.parsed is not None else schema.model_validate_json(resp.text)
        return parsed, self._usage(resp)

    def write(self, system, user, tier="smart", web_search=False):
        from google.genai import types

        tools = [types.Tool(google_search=types.GoogleSearch())] if web_search else None
        resp = self.client.models.generate_content(
            model=_model(self.name, tier), contents=user,
            # Thinking tokens count against max_output_tokens on Gemini, so keep thinking
            # light and leave room for a 10,000-word issue.
            config=types.GenerateContentConfig(
                system_instruction=system, max_output_tokens=65536, tools=tools,
                thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)),
        )
        return (resp.text or "").strip(), self._usage(resp)


def make_llm():
    return GeminiVertex() if os.environ.get("LLM_PROVIDER") == "gemini" else ClaudeVertex()
