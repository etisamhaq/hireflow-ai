"""The agent loop, run inside workflows.

An agent here is: a system prompt, a model call (an activity), and optional tools (also
activities). The loop itself is plain workflow code, so it is durable: every model answer and
tool result is in the event history, and a crashed worker resumes the loop mid-conversation
without calling the model again.

Only workflow-safe code here: no I/O, no clock, no randomness.
"""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from hireflow.activities.ai import llm_chat
    from hireflow.shared import LLM_TASK_QUEUE, LLMMessage, LLMRequest, LLMResponse

LLM_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=60),
    maximum_attempts=8,
    non_retryable_error_types=["LLMBadRequest"],
)


class AgentError(Exception):
    pass


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[[dict], Awaitable[Any]]

    def spec(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.parameters,
        }}


async def _call(request: LLMRequest) -> LLMResponse:
    return await workflow.execute_activity(
        llm_chat,
        request,
        task_queue=LLM_TASK_QUEUE,
        start_to_close_timeout=timedelta(seconds=90),
        retry_policy=LLM_RETRY,
        summary=f"{request.agent} agent",
    )


def parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in prose or code fences: take the outermost object."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in the answer")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("the answer is not a JSON object")
    return value


async def ask_json(agent: str, system: str, user: str, *, fast: bool = False) -> dict:
    """One question, one JSON answer. If the answer is not valid JSON, the agent is told what
    went wrong and asked again (a small self-correction loop)."""
    messages = [LLMMessage("system", system), LLMMessage("user", user)]
    for _ in range(3):
        response = await _call(LLMRequest(agent=agent, messages=messages, json_mode=True,
                                          fast=fast))
        try:
            return parse_json(response.content)
        except (ValueError, json.JSONDecodeError) as exc:
            messages += [
                LLMMessage("assistant", response.content),
                LLMMessage("user", f"That was not valid JSON ({exc}). Answer again with only "
                                   "the JSON object."),
            ]
    raise AgentError(f"{agent} agent did not return valid JSON")


async def run_agent(agent: str, system: str, user: str, tools: list[Tool],
                    *, max_turns: int = 6) -> dict:
    """The classic agent loop: the model either calls tools or gives its final JSON answer."""
    by_name = {t.name: t for t in tools}
    messages = [LLMMessage("system", system), LLMMessage("user", user)]
    for _ in range(max_turns):
        response = await _call(LLMRequest(agent=agent, messages=messages,
                                          tools=[t.spec() for t in tools]))
        if not response.tool_calls:
            try:
                return parse_json(response.content)
            except (ValueError, json.JSONDecodeError) as exc:
                messages += [
                    LLMMessage("assistant", response.content),
                    LLMMessage("user", f"Your final answer must be only the JSON object ({exc})."),
                ]
                continue
        messages.append(LLMMessage("assistant", response.content, tool_calls=response.tool_calls))
        for call in response.tool_calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
                tool = by_name[name]
                result = await tool.run(args)
                content = json.dumps(result, default=str)
            except KeyError:
                content = json.dumps({"error": f"unknown tool {name}"})
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                content = json.dumps({"error": f"bad arguments: {exc}"})
            messages.append(LLMMessage("tool", content, tool_call_id=call["id"], name=name))
    raise AgentError(f"{agent} agent did not finish in {max_turns} turns")
