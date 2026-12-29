# Workflows and activities

**Workflow:** the plan, written as normal Python. Temporal records every step in an event history. If the worker dies, another worker replays the history to rebuild the exact state and carries on.

**Activity:** one step that touches the outside world, such as an LLM call, an email or a database write. Activities can fail and are retried. Their results are saved in the history, so a replay never runs them again.

## The rule: workflows must be deterministic

Replaying the same history must make the same decisions. So workflow code must not:
- read the clock: use `workflow.now()`
- use randomness: use `workflow.random()` or `workflow.uuid4()`
- do I/O, call APIs or read settings and files: put that in an activity
- use threads, or `asyncio` features that depend on real time

In HireFlow:
- How long to wait comes **in the workflow input** (`Timing`), and is never read from settings inside the workflow (`shared.py`).
- "Today" for the scheduler agent comes from `workflow.now()` (`workflows/candidate.py`, `_propose_slots`).
- Workflow files import activity modules inside `workflow.unsafe.imports_passed_through()`. The sandbox then doesn't re-import `httpx`, `sqlite3` and the rest on every replay.

## Where to look

- `workflows/candidate.py`: the main workflow, about 300 lines of plain business logic
- `activities/services.py`: plain `def` activities, run in a thread pool
- `activities/ai.py`: the async `llm_chat` activity

## Idempotent activities

An activity can run more than once, for example when it succeeds but the worker crashes before reporting the result. So:
- `send_email` stores a key made of workflow ID, run ID and activity ID. A retry inserts nothing new (`INSERT OR IGNORE`).
- `book_interview` returns the existing booking if the same candidate already holds that slot.
- `create_work_email` and `order_laptop` derive their IDs from the candidate, so a retry finds the same record.
