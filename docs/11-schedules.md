# Schedules

Schedules replace cron. Temporal starts a workflow on a timetable, and you can pause, trigger, backfill and see them in the UI.

`uv run hireflow-schedules` creates (or updates) two:

| Schedule | Every | Starts | What it does |
|---|---|---|---|
| `hireflow-daily-digest` | 24 h | `PipelineDigestWorkflow` | Lists open candidates per job, and the digest agent emails each recruiter a summary |
| `hireflow-sla-watch` | 1 h | `SlaWatchWorkflow(3.0)` | Emails people about candidates waiting for them for more than 3 days |

Both use:
- **Overlap policy `SKIP`:** if a run is still going, the next one is skipped, never run twice at once.
- **Catch-up window 1 h:** if the server was down at the scheduled time, it still runs if it's back within an hour.

Code: `src/hireflow/schedules.py` and `workflows/scheduled.py`.

## Try it

- **Ops → Run now** triggers a schedule immediately (`handle.trigger()`).
- From the CLI: `temporal schedule list`, `temporal schedule trigger --schedule-id hireflow-daily-digest`, `temporal schedule toggle --pause ...`.
- In the Temporal UI, open **Schedules**.
