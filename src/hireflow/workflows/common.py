"""Helpers shared by the workflows."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services
    from hireflow.shared import Email

# Simulated services: retry quickly a few times, then give up and let the workflow decide.
SERVICE_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=20),
    maximum_attempts=5,
)


async def call(activity: Callable[..., Any], *args: Any, timeout: float = 30,
               heartbeat: float | None = None, summary: str | None = None) -> Any:
    return await workflow.execute_activity(
        activity,
        args=list(args),
        start_to_close_timeout=timedelta(seconds=timeout),
        heartbeat_timeout=timedelta(seconds=heartbeat) if heartbeat else None,
        retry_policy=SERVICE_RETRY,
        summary=summary,
    )


async def send_email(to: str, subject: str, body: str, action: dict | None = None) -> None:
    await call(services.send_email, Email(to=to, subject=subject, body=body, action=action),
               summary=f"email {to}: {subject[:40]}")


async def wait_with_reminder(
    ready: Callable[[], bool],
    reminder_after: float,
    timeout: float,
    remind: Callable[[], Awaitable[None]],
) -> bool:
    """Wait for `ready()` with a durable timer: remind once, then give up at `timeout`.

    These timers live in the Temporal server, not in this process. The worker can be stopped for
    the whole wait; when the timer fires, any worker picks the workflow up again.
    """
    try:
        await workflow.wait_condition(ready, timeout=timedelta(seconds=reminder_after))
        return True
    except asyncio.TimeoutError:
        await remind()
    try:
        await workflow.wait_condition(ready, timeout=timedelta(seconds=max(timeout - reminder_after, 1)))
        return True
    except asyncio.TimeoutError:
        return False


def clamp(value: Any, low: float, high: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))
