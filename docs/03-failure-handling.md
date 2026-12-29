# Failure handling: retries, timeouts, heartbeats

## Retry policies

| Activities | Policy | Where |
|---|---|---|
| LLM calls | 2 s, doubling, up to 60 s, 8 attempts. `LLMBadRequest` is not retried. | `agents/runtime.py` `LLM_RETRY` |
| Simulated services | 1 s, doubling, up to 20 s, 5 attempts | `workflows/common.py` `SERVICE_RETRY` |
| `notify_job` | Default (unlimited), because the job must get the event | `workflows/candidate.py` `_stage` |

**Non-retryable errors** are raised as `ApplicationError(..., non_retryable=True)`:
- `SlotTaken`, when a booking fails (the workflow chooses new times instead)
- `OutOfStock`, when a laptop order fails (the saga undoes the earlier steps)
- `JobNotFound`
- `LLMBadRequest`

Retrying these would fail the same way, so the workflow decides what to do next.

## Timeouts

- `start_to_close_timeout` on every activity: the longest one attempt may take.
- `schedule_to_close_timeout` on the Nexus operation: the longest the whole operation may take, including retries.

## Heartbeats

Long activities report that they're alive:
- `parse_cv_folder` heartbeats after every file with its progress. If the worker dies, Temporal notices within `heartbeat_timeout` (10 s), and the retry **resumes from the last reported file** (`activity.info().heartbeat_details`).
- `run_check` heartbeats while it waits for the "provider".

## Try it

In the web app, open **Ops**:
- **groq_down:** every AI call now falls back to Cloudflare. The audit trail shows `cloudflare / @cf/meta/...`.
- Stop the worker (Ctrl+C) in the middle of a bulk import, then start it again. The import continues from where it stopped.
- Stop the worker for a while during any wait. Nothing is lost, and timers that fired meanwhile are handled when it comes back.
