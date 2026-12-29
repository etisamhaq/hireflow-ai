"""Groq Cloud first, Cloudflare Workers AI as fallback. Both speak the OpenAI chat format."""

import json
import logging
from dataclasses import dataclass
from datetime import timedelta

import httpx
from temporalio.exceptions import ApplicationError

from hireflow import db
from hireflow.config import get_settings
from hireflow.shared import LLMMessage, LLMRequest, LLMResponse

logger = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(60.0, connect=10.0)


@dataclass
class Provider:
    name: str
    url: str
    token: str
    model: str


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool, retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


def providers(fast: bool) -> list[Provider]:
    s = get_settings()
    found: list[Provider] = []
    if s.groq_api_key:
        found.append(Provider(
            "groq", "https://api.groq.com/openai/v1/chat/completions", s.groq_api_key,
            s.groq_fast_model if fast else s.groq_model,
        ))
    if s.cloudflare_api_token and s.cloudflare_account_id:
        found.append(Provider(
            "cloudflare",
            f"https://api.cloudflare.com/client/v4/accounts/{s.cloudflare_account_id}"
            "/ai/v1/chat/completions",
            s.cloudflare_api_token,
            s.cloudflare_model,
        ))
    return found


def _message(m: LLMMessage) -> dict:
    out: dict = {"role": m.role, "content": m.content or ""}
    if m.tool_calls:
        out["tool_calls"] = m.tool_calls
    if m.tool_call_id:
        out["tool_call_id"] = m.tool_call_id
    if m.name and m.role == "tool":
        out["name"] = m.name
    return out


async def _call(client: httpx.AsyncClient, p: Provider, req: LLMRequest) -> LLMResponse:
    if p.name == "groq" and db.fault("groq_down"):
        raise ProviderError("Groq is down (simulated)", retryable=True)
    body: dict = {
        "model": p.model,
        "messages": [_message(m) for m in req.messages],
        "max_tokens": req.max_tokens,
        "temperature": 0.2,
    }
    if req.tools:
        body["tools"] = req.tools
    if req.json_mode and not req.tools:
        body["response_format"] = {"type": "json_object"}
    try:
        r = await client.post(p.url, json=body, headers={"Authorization": f"Bearer {p.token}"})
    except httpx.HTTPError as exc:
        raise ProviderError(f"{p.name}: {type(exc).__name__}", retryable=True) from exc
    if r.status_code == 429 or r.status_code >= 500:
        after = r.headers.get("retry-after")
        raise ProviderError(
            f"{p.name}: HTTP {r.status_code}", retryable=True,
            retry_after=float(after) if after and after.replace(".", "").isdigit() else None,
        )
    if r.status_code >= 400:
        raise ProviderError(f"{p.name}: HTTP {r.status_code} {r.text[:300]}", retryable=False)
    data = r.json()
    message = data["choices"][0]["message"]
    calls = [
        {"id": c["id"], "type": "function",
         "function": {"name": c["function"]["name"],
                      "arguments": c["function"].get("arguments") or "{}"}}
        for c in message.get("tool_calls") or []
    ]
    content = message.get("content") or ""
    if isinstance(content, (dict, list)):
        content = json.dumps(content)
    return LLMResponse(
        content=content,
        tool_calls=calls,
        provider=p.name,
        model=p.model,
        tokens=int((data.get("usage") or {}).get("total_tokens") or 0),
    )


async def chat(req: LLMRequest) -> LLMResponse:
    """Try each provider in order. Raise an ApplicationError for Temporal to retry (or not)."""
    candidates = providers(req.fast)
    if not candidates:
        raise ApplicationError("No LLM provider configured", non_retryable=True)
    errors: list[ProviderError] = []
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        for p in candidates:
            try:
                return await _call(client, p, req)
            except ProviderError as exc:
                logger.warning("LLM provider failed, trying the next one: %s", exc)
                errors.append(exc)
    summary = "; ".join(str(e) for e in errors)
    if not any(e.retryable for e in errors):
        # A bad request will fail the same way next time: don't retry.
        raise ApplicationError(f"All LLM providers rejected the request: {summary}",
                               type="LLMBadRequest", non_retryable=True)
    delay = max((e.retry_after or 0) for e in errors)
    raise ApplicationError(
        f"All LLM providers failed: {summary}", type="LLMUnavailable",
        next_retry_delay=timedelta(seconds=delay) if delay else None,
    )
