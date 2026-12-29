# Workers and task queues

A worker polls a **task queue** and runs whatever tasks come in. Splitting work across queues lets each kind of work scale and be limited separately.

`src/hireflow/worker.py` starts three workers in one process:

| Task queue | Namespace | Runs | Why separate |
|---|---|---|---|
| `hireflow` | default | All workflows; simulated services (sync, in a thread pool of 20) | General work |
| `hireflow-llm` | default | `llm_chat` only, `max_concurrent_activities=4` | Protects the LLM providers' rate limits. Scale it alone if AI calls queue up. |
| `hireflow-checks` | `checks` | `BackgroundCheckWorkflow` and the Nexus handler | Another team's service, in its own namespace |

Workflows choose the queue per activity: `workflow.execute_activity(llm_chat, ..., task_queue=LLM_TASK_QUEUE)`.

## Scaling

Run `uv run hireflow-worker` twice. Both poll the same queues and Temporal shares the tasks between them. Stop one in the middle of a run: its tasks time out and the other picks them up.

## Sync vs async activities

- Simulated services are plain `def` (SQLite and `time.sleep`). The worker runs them in a `ThreadPoolExecutor`, given as `activity_executor`.
- `llm_chat` and the Temporal-client activities are `async def`, and run on the worker's event loop.
