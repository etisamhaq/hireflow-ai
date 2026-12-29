# Cancellation

A candidate withdraws, or a job closes. The workflow must stop, but it must also **clean up**: cancel interview bookings, tell the candidate, and update the job.

## How it works (`CandidateWorkflow.run`)

```python
try:
    return await self._hire()
except asyncio.CancelledError:
    await self._clean_up_after_cancel()   # activities still run after a cancel
    raise                                 # the workflow ends as "Cancelled"
```

- A cancel request makes the current `await` raise `CancelledError`, whether it's a timer, an activity or a child.
- Running children get the cancellation too.
- After catching it, the workflow can still run activities. Re-raising marks the workflow as cancelled, not failed.

## Who cancels

| From | How | Code |
|---|---|---|
| Web app, "Withdraw" | `handle.cancel()` | `api/app.py` `withdraw` |
| JobWorkflow, when the job closes | `workflow.get_external_workflow_handle(id).cancel()` for every candidate not interviewed yet | `workflows/job.py` `_close` |

The second shows a workflow cancelling **other** workflows. Candidates already interviewed, or with an offer, keep going.

## Cancel vs terminate

**Cancel** asks the workflow to stop and lets it clean up. **Terminate** kills it immediately, and no code runs. Use terminate only for broken workflows.
