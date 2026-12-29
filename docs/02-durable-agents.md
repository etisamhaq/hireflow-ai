# Durable agents

An AI agent is a loop: ask the model, run the tools it asks for, give it the results, and repeat until it answers. In HireFlow **the loop is workflow code, and every model call and tool call is an activity** (`agents/runtime.py`).

```text
workflow: run_agent("scheduler", ...)
  ├─ activity llm_chat     → "call get_free_slots(from_date=2027-01-04)"
  ├─ activity get_free_slots → ["2027-01-05T10:00", ...]
  └─ activity llm_chat     → {"slots": [...], "email_subject": ..., "email_body": ...}
```

What you get from this:
- **Crash in the middle:** if the worker dies after the tool call, the new worker replays the first model answer and the tool result from the history, then makes only the last model call. Nothing runs twice, and nothing is paid for twice.
- **Each call is visible:** in the Temporal UI, every model call is an activity, with its input (prompt), output (answer), duration and retries. The activity `summary` says which agent made it.
- **Self-correction:** if the model returns invalid JSON, `ask_json` tells it what was wrong and asks again. This is also recorded in the history.
- **Guard rails in code:** the scheduler agent may only offer slots that the tool really returned (`_propose_slots`), and the offer agent's salary is clamped to the band. The model suggests, and the code checks.

## Fairness

Screening AI is high-risk. In HireFlow:
- `anonymize_cv` removes the name, contact details, links and personal data (date of birth, nationality and so on) before the screening agent sees the CV.
- The prompts tell every agent to judge only job-related evidence and not to penalise career gaps (`agents/prompts.py`).
- Agents only recommend. Every move forward or rejection is a person's Update.
- Every AI call is logged with its agent, provider, model and tokens ([interceptors](16-interceptors.md)).

## Two providers

`llm/providers.py` tries Groq, then Cloudflare. A bad request (HTTP 400) is non-retryable. If both providers are rate-limited, the activity fails with `next_retry_delay` taken from the `Retry-After` header, so Temporal waits as long as the provider asked.

## The official alternative

Temporal's OpenAI Agents SDK integration (generally available since March 2026) uses the same idea: the agent loop runs in a workflow, and model calls are activities. HireFlow writes the loop by hand so you can see every piece. See [exercises](exercises.md).
