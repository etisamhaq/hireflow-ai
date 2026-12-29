# Overview

![Architecture](architecture.svg)

## The pieces

| Piece | What it is | Code |
|---|---|---|
| Temporal server | Stores every workflow's event history, timers and task queues | `hireflow-dev-server` |
| Workers | Run the workflow and activity code | `src/hireflow/worker.py` |
| API and web app | Starts workflows, sends them messages, reads their state | `src/hireflow/api/app.py` |
| Simulated world | Email, calendars, HR system, IT, laptops (SQLite) | `src/hireflow/db.py`, `activities/services.py` |
| LLMs | Groq Cloud, with Cloudflare Workers AI as the fallback | `src/hireflow/llm/providers.py` |

The API keeps no hiring state of its own. Everything about a candidate (stage, scores, who it's waiting for, history) lives in that candidate's workflow, and the API reads it with a Query.

## Workflows

| Workflow | One per | Job |
|---|---|---|
| `CandidateWorkflow` | candidate and job | The whole journey, from application to first day |
| `InterviewWorkflow` | interviewer | Interview kit, then wait for feedback (child) |
| `OnboardingWorkflow` | hire | Accounts, HR record, laptop, as a saga (child) |
| `JobWorkflow` | job | Entity: prepares the job, tracks candidates, closes the job |
| `BulkImportWorkflow` | import | Reads a folder of CVs, starts candidates in parallel |
| `PipelineDigestWorkflow` | schedule run | Daily AI digest for recruiters |
| `SlaWatchWorkflow` | schedule run | Hourly reminder about candidates who waited too long |
| `BackgroundCheckWorkflow` | check | The checks team's workflow, behind Nexus, in namespace `checks` |

## Agents

All agents answer in JSON, and all are called from workflow code through one activity, `llm_chat`.

| Agent | Called by | Tools |
|---|---|---|
| Job | JobWorkflow | none |
| Screening | CandidateWorkflow | none (sees only the anonymised CV) |
| Scheduler | CandidateWorkflow | `get_free_slots` (an activity) |
| Interview kit | InterviewWorkflow | none |
| Feedback | CandidateWorkflow | none |
| Offer and counter-offer | CandidateWorkflow | none |
| Communication | CandidateWorkflow | none (fast model) |
| Digest | PipelineDigestWorkflow | none (fast model) |

## One candidate, step by step

```text
apply ─► screening agent ─► recruiter review ─► scheduler agent ─► candidate picks a time
   (Update-With-Start)          (Update, validator,      (tool: calendar)    (Signal, 3-day timer,
                                 reminder, escalation)                          reminder)
 ─► book the panel (saga) ─► interviews: 1 child workflow per interviewer, in parallel
 ─► feedback agent ─► hiring manager decision (Update) ─► checks in parallel (Nexus + activities)
 ─► offer agent ─► offer approval (Update, salary-band validator) ─► offer (Signal, 7-day expiry,
    counter-offers) ─► onboarding saga (child) ─► hired
```

At any point, cancelling the workflow (the candidate withdraws, or the job closes) runs the clean-up: bookings are cancelled and the candidate is emailed.
