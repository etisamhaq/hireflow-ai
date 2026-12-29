# Parallel agents and child workflows

HireFlow runs work in parallel in four places:

| What | How | Code |
|---|---|---|
| Screening many CVs | Bulk import starts a workflow per candidate at once | `workflows/bulk.py` |
| Interviews | One **child workflow** per interviewer, all awaited together | `workflows/candidate.py`, step 3 |
| Checks | Nexus operation and two activities, together | `workflows/candidate.py`, step 5 |
| Bookings | (sequential on purpose: see [sagas](07-sagas.md)) | `_book_panel` |

```python
self.feedback = list(await asyncio.gather(*[
    workflow.execute_child_workflow(InterviewWorkflow.run, InterviewInput(...),
                                    id=f"{me}-interview-{n}")
    for n, interviewer in enumerate(spec.interviewers, 1)
]))
```

`asyncio.gather` is deterministic in a workflow: Temporal records each result as it arrives.

## Why a child workflow, not an activity?

Each interviewer's part:
- has its **own agent call** (the interview kit),
- **waits for days** for that interviewer's Signal, with its own reminders,
- has its **own ID** (`cand-...-interview-1`), so the web app and the inbox can signal it directly,
- has its **own history**, which keeps the parent's history small.

An activity can't wait for a Signal. A child workflow can.

`OnboardingWorkflow` is also a child: it groups the saga, and its history shows the undo steps on their own.

## Parent close policy

Children use the default policy: if the candidate's workflow is cancelled, the cancellation reaches its interview children too.
