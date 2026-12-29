# The job entity: Entity Workflow and Continue-As-New

`JobWorkflow` is one long-lived workflow per job. It's the job's "object":
- it prepares the job: the job agent writes the description and the rubric,
- it receives an event from every candidate at every stage (`candidate_event` Signal),
- it answers "who is where" through a Query (`summary`), which drives the web app's board,
- it closes the job and cancels early-stage candidates.

## Continue-As-New

Every Signal adds events to the history. A popular job could reach thousands. Temporal limits history size (and replay gets slower), so after `EVENTS_PER_RUN` events (25, small on purpose for the demo), the workflow does this:

```python
await workflow.wait_condition(workflow.all_handlers_finished)   # finish handlers first
self.state.generation += 1
workflow.continue_as_new(self.state)
```

This ends the current run and starts a new run **with the same workflow ID** and the state as input. Callers don't notice, because Signals and Queries go to whichever run is current.

It also continues as new when the server suggests it (`workflow.info().is_continue_as_new_suggested()`).

The web app shows "Entity run #N" on each job: import the sample CVs twice to see it go up.

## Rules

- Everything the workflow needs must be in the state passed on (`JobState`).
- Wait for `all_handlers_finished` first, or a half-processed Signal could be lost.
- Don't call Continue-As-New from inside an Update handler.
