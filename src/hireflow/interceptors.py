"""A worker interceptor: one place that sees every activity run.

It writes an audit trail of every step (and, for AI calls, which agent used which provider,
model and how many tokens) without touching any workflow or activity code. Hiring decisions
supported by AI should be auditable, and this is where that comes for free.
"""

import asyncio
import time
from typing import Any

from temporalio import activity
from temporalio.worker import (
    ActivityInboundInterceptor,
    ExecuteActivityInput,
    Interceptor,
)

from hireflow import db
from hireflow.shared import LLMRequest, LLMResponse


class AuditInterceptor(Interceptor):
    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        return _AuditActivity(next)


class _AuditActivity(ActivityInboundInterceptor):
    async def execute_activity(self, input: ExecuteActivityInput) -> Any:
        info = activity.info()
        started = time.monotonic()
        detail: dict[str, Any] = {}
        if input.args and isinstance(input.args[0], LLMRequest):
            detail["agent"] = input.args[0].agent
        outcome = "ok"
        try:
            result = await self.next.execute_activity(input)
            if isinstance(result, LLMResponse):
                detail.update(provider=result.provider, model=result.model, tokens=result.tokens)
            return result
        except BaseException as exc:
            outcome = f"error: {type(exc).__name__}: {exc}"[:300]
            raise
        finally:
            await asyncio.to_thread(
                db.audit, info.activity_type, info.workflow_id, info.attempt,
                int((time.monotonic() - started) * 1000), outcome, detail or None,
            )
