# Signal-With-Start and Update-With-Start

Both answer the same question: "send this message to the workflow, and **start it first if it isn't running**", in one atomic call.

## Update-With-Start: applying (`activities/temporal_ops.py`)

The candidate's workflow ID comes from the job and the email: `cand-{job}-{sha256(email)}`. Applying is one call:

```python
start = WithStartWorkflowOperation("CandidateWorkflow", CandidateInput(...), id=candidate_id,
                                   id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING, ...)
handle = await client.start_update_with_start_workflow("register", email,
                                                       start_workflow_operation=start, ...)
receipt = await handle.result()     # ApplicationReceipt(duplicate=True/False)
```

- First application: the workflow starts, and `register` returns `duplicate=False`.
- Same person again: the existing workflow gets the Update, and it returns `duplicate=True`.

There's no race between "check if exists" and "start". The bulk import uses the same function, so importing the same folder twice adds nobody new.

## Signal-With-Start: job events (`notify_job`)

At every stage change, the candidate tells its job. The activity uses Signal-With-Start, so the event is delivered even if the job's entity workflow isn't running (for example after it was reset). It's started with the job spec and then receives the Signal.

## Why activities?

A workflow can't call With-Start on another workflow. It needs a client, which activities have (`activity.client()`).
