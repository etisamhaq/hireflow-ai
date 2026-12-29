# HireFlow

A multi-agent hiring pipeline built on [Temporal](https://temporal.io). AI agents screen CVs, schedule interviews, write interview kits, summarise feedback and draft offers. People make every decision. Temporal keeps each candidate's journey alive for days or weeks, through crashes, restarts and long waits.

It's a learning project. It uses the important Temporal features for agentic AI, each one for a real reason, and every feature has a short doc in [`docs/`](docs/README.md). New to Temporal? Read [Temporal in 5 minutes](docs/temporal-in-5-minutes.md) and the [glossary](docs/glossary.md).

![Architecture](docs/architecture.svg)

## What it does

1. A recruiter opens a job. The **job agent** writes the description and a screening rubric.
2. Candidates apply, one by one or as a bulk import. Each application starts its own `CandidateWorkflow`. The same person applying twice reaches the same workflow.
3. The **screening agent** scores the anonymised CV against the rubric and explains why. The recruiter approves or rejects. If nobody reviews it in time, it's escalated to the hiring manager.
4. The **scheduler agent** uses the calendar as a tool and emails three times. The workflow waits up to 3 days for the candidate, with a reminder after 2.
5. Each interviewer gets an AI **interview kit**, in a child workflow per interviewer, all in parallel. The **feedback agent** summarises their feedback, and the hiring manager decides.
6. Background (through **Nexus**, in another namespace), reference and right-to-work checks run in parallel.
7. The **offer agent** suggests a salary inside the band. The hiring manager approves it, and a validator refuses anything outside the band. The candidate can accept, decline or counter, and the offer expires after 7 days.
8. **Onboarding** is a saga: work email, then HR record, then laptop. If a step fails, the earlier ones are undone.

AI never rejects or hires anyone on its own, screening never sees names or personal details, and every AI call is in the audit trail.

## Run it

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). Docker isn't needed: the Temporal dev server is downloaded by the Python SDK.

```bash
uv sync
cp .env.example .env    # then add your keys, see below
```

Then run each of these in its own terminal:

```bash
uv run hireflow-dev-server   # Temporal on localhost:7233, UI on http://localhost:8233
uv run hireflow-worker       # all workers
uv run hireflow-api          # web app on http://localhost:8000
uv run hireflow-schedules    # once: creates the digest and SLA schedules
```

Open http://localhost:8000 to use the app.

![Jobs board](docs/images/jobs.png)
 It has four pages:
- **Jobs:** create a job and click **Import sample CVs**.
- **Inbox:** answer as the recruiter, the candidate, the interviewers or the hiring manager. Each email has the buttons for that person.
- **Apply:** submit an application yourself.
- **Ops:** switch on simulated failures and watch what Temporal does.

![Inbox](docs/images/inbox.png)

The whole process runs on a fast clock: `HIREFLOW_SECONDS_PER_DAY=60` means one "day" of waiting lasts one minute. Set it to `86400` for real time.

### Settings (`.env`)

| Variable | What it's for |
|---|---|
| `GROQ_API_KEY` | Main LLM provider (Groq Cloud) |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Fallback LLM provider (Cloudflare Workers AI) |
| `HIREFLOW_ENCRYPTION_KEY` | AES-256 key for the payload codec. Create one with `python -c "import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"` |
| `GROQ_MODEL`, `GROQ_FAST_MODEL`, `CLOUDFLARE_MODEL` | Optional model overrides |
| `HIREFLOW_SECONDS_PER_DAY` | Length of one "day" in seconds (default 60) |
| `HIREFLOW_USE_NEXUS` | `false` runs the background check as a normal activity |

### See decrypted data in the Temporal UI

Every payload is encrypted before it reaches Temporal, so the UI shows ciphertext. To read it, open the Temporal UI, click the glasses icon (Data Encoder), and set the codec server to `http://localhost:8000/codec`.

## Tests

```bash
uv run pytest
```

The tests use fake activities, so they make no AI calls. They run on Temporal's **time-skipping** test server, where a 3-day wait passes in milliseconds, and include a **replay** test that fails if a code change would break workflows that are already running.

## Project layout

```text
src/hireflow/
  workflows/    candidate, interview (child), onboarding (saga), job (entity),
                bulk import, scheduled (digest, SLA), checks (Nexus service)
  activities/   ai (LLM calls), services (email, calendar, checks, onboarding), temporal_ops
  agents/       prompts and the durable agent loop
  llm/          Groq -> Cloudflare fallback client
  api/          FastAPI app, web UI and codec server
  codec.py      payload encryption
  interceptors.py  audit trail of every activity
  worker.py, devserver.py, schedules.py
tests/          time-skipping, saga, cancellation, replay, Continue-As-New, codec
docs/           one page per Temporal concept
```
