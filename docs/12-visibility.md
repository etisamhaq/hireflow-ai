# Finding workflows: search attributes and visibility

Custom **search attributes** are indexed fields on a workflow that you can filter by. HireFlow registers three (`shared.py`, registered by `hireflow-dev-server`):

| Attribute | Type | Set |
|---|---|---|
| `HireflowJobId` | Keyword | At start (candidate and job workflows) |
| `HireflowStage` | Keyword | At start, then upserted at every stage change |
| `HireflowScore` | Double | Upserted after screening |

```python
workflow.upsert_search_attributes([SA_STAGE.value_set(stage.value)])
```

## Used by

- `list_open_candidates` (digest and SLA schedules):
  `WorkflowType = 'CandidateWorkflow' AND ExecutionStatus = 'Running' AND HireflowStage NOT IN (...)`
- You, in the Temporal UI's search box. Try:
  - `HireflowStage = 'awaiting_decision'`
  - `HireflowScore >= 80 AND HireflowJobId = '<job id>'`
  - `HireflowStage = 'offer_sent' AND StartTime > '2026-12-01T00:00:00Z'`

## Static summary

Workflows are started with `static_summary` (for example "Amina Yusuf for backend-...") and activities with `summary`. These show in the UI's list and timeline, so you can tell runs apart without opening them.

Search attributes are **not encrypted** by the codec, so HireFlow keeps personal data out of them (no names or emails).
