"""HireFlow API and web app: `uv run hireflow-api`, then open http://localhost:8000.

The API never holds hiring state itself. It starts workflows, sends them Signals and Updates,
asks them Queries, and lists them through Temporal's visibility (search attributes).
"""

import json
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google.protobuf import json_format
from pydantic import BaseModel, Field
from temporalio.api.common.v1 import Payloads
from temporalio.client import Client, WorkflowUpdateFailedError
from temporalio.common import SearchAttributePair, TypedSearchAttributes
from temporalio.service import RPCError

from hireflow import db
from hireflow.activities.temporal_ops import (
    candidate_id_for,
    job_workflow_id,
    submit_application_with_client,
)
from hireflow.client import connect
from hireflow.codec import EncryptionCodec
from hireflow.config import get_settings
from hireflow.shared import (
    SA_JOB_ID,
    Application,
    BulkImportInput,
    CandidateStatus,
    Feedback,
    JobSpec,
    JobState,
    OfferApproval,
    OfferReply,
    Review,
    SlotReply,
    Timing,
)

STATIC = Path(__file__).parent / "static"
SAMPLE_CVS = Path(__file__).resolve().parents[1] / "samples" / "cvs"
state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    state["client"] = await connect()
    yield


app = FastAPI(title="HireFlow", lifespan=lifespan)
# The Temporal UI (localhost:8233) calls our codec endpoints to show decrypted payloads.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8233", "http://127.0.0.1:8233"],
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["*"],
    allow_credentials=True,
)


def client() -> Client:
    return state["client"]


def timing() -> Timing:
    return Timing.from_days_scale(get_settings().seconds_per_day)


def error_message(exc: BaseException) -> str:
    cause = getattr(exc, "cause", None)
    return str(cause or exc)


# ---------- jobs ----------


class JobCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    notes: str = Field(min_length=10, max_length=4000)
    salary_min: int = Field(gt=0)
    salary_max: int = Field(gt=0)
    currency: str = "USD"
    recruiter: str
    hiring_manager: str
    interviewers: list[str] = Field(min_length=1, max_length=5)


def load_spec(job_id: str) -> JobSpec:
    with db.connect() as conn:
        row = conn.execute("SELECT spec FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Job not found")
    return JobSpec(**json.loads(row["spec"]))


@app.post("/api/jobs")
async def create_job(body: JobCreate) -> dict:
    if body.salary_min > body.salary_max:
        raise HTTPException(400, "The minimum salary is above the maximum")
    slug = re.sub(r"[^a-z0-9]+", "-", body.title.lower()).strip("-")[:30]
    job_id = f"{slug}-{uuid.uuid4().hex[:4]}"
    spec = JobSpec(job_id=job_id, **body.model_dump())
    with db.connect() as conn:
        conn.execute("INSERT INTO jobs (job_id, spec, created_at) VALUES (?, ?, ?)",
                     (job_id, json.dumps(spec.__dict__), db.now()))
    await client().start_workflow(
        "JobWorkflow", JobState(spec=spec), id=job_workflow_id(job_id),
        task_queue=get_settings().task_queue,
        search_attributes=TypedSearchAttributes([SearchAttributePair(SA_JOB_ID, job_id)]),
        static_summary=f"Job: {body.title}",
    )
    return {"job_id": job_id}


@app.get("/api/jobs")
async def list_jobs() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT job_id, created_at FROM jobs ORDER BY created_at DESC").fetchall()
    jobs = []
    for row in rows:
        try:
            summary = await client().get_workflow_handle(job_workflow_id(row["job_id"])).query(
                "summary", result_type=JobState)
        except RPCError:
            continue
        spec = summary.spec
        jobs.append({
            **spec.__dict__, "open": summary.open, "ready": bool(spec.description),
            "generation": summary.generation, "created_at": row["created_at"],
            "candidates": sorted((c.__dict__ for c in summary.candidates.values()),
                                 key=lambda c: -(c["score"] or 0)),
        })
    return jobs


@app.post("/api/jobs/{job_id}/close")
async def close_job(job_id: str) -> dict:
    await client().get_workflow_handle(job_workflow_id(job_id)).signal("close_job")
    return {"ok": True}


class ApplyBody(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    cv_text: str = Field(min_length=50, max_length=20000)


@app.post("/api/jobs/{job_id}/apply")
async def apply(job_id: str, body: ApplyBody) -> dict:
    spec = load_spec(job_id)
    if not spec.rubric:
        raise HTTPException(409, "The job agent is still preparing this job. Try again shortly.")
    summary = await client().get_workflow_handle(job_workflow_id(job_id)).query(
        "summary", result_type=JobState)
    if not summary.open:
        raise HTTPException(409, "This job is closed")
    app_ = Application(job_id, candidate_id_for(job_id, body.email), body.name,
                       body.email.lower(), body.cv_text)
    receipt = await submit_application_with_client(client(), app_, timing(),
                                                   get_settings().use_nexus)
    return receipt.__dict__


@app.post("/api/jobs/{job_id}/import-samples")
async def import_samples(job_id: str) -> dict:
    load_spec(job_id)
    workflow_id = f"import-{job_id}-{uuid.uuid4().hex[:6]}"
    await client().start_workflow(
        "BulkImportWorkflow",
        BulkImportInput(job_id, str(SAMPLE_CVS), timing(), get_settings().use_nexus),
        id=workflow_id, task_queue=get_settings().task_queue,
    )
    return {"workflow_id": workflow_id}


@app.get("/api/samples")
async def samples() -> list[dict]:
    return [{"file": p.name, "text": p.read_text(encoding="utf-8")}
            for p in sorted(SAMPLE_CVS.glob("*.txt"))]


# ---------- candidates ----------


@app.get("/api/candidates/{workflow_id}")
async def candidate(workflow_id: str) -> dict:
    handle = client().get_workflow_handle(workflow_id)
    status = await handle.query("status", result_type=CandidateStatus)
    described = await handle.describe()
    return {**_dump(status), "workflow_status": described.status.name if described.status else ""}


def _dump(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return {k: _dump(getattr(value, k)) for k in value.__dataclass_fields__}
    if isinstance(value, list):
        return [_dump(v) for v in value]
    return value


async def _update(workflow_id: str, name: str, arg: Any) -> dict:
    try:
        result = await client().get_workflow_handle(workflow_id).execute_update(name, arg)
    except WorkflowUpdateFailedError as exc:
        # The validator rejected it: nothing changed in the workflow.
        raise HTTPException(400, error_message(exc)) from exc
    except RPCError as exc:
        raise HTTPException(409, exc.message) from exc
    return {"result": result}


class ReviewBody(BaseModel):
    approve: bool
    by: str
    note: str = ""


@app.post("/api/candidates/{workflow_id}/review")
async def review(workflow_id: str, body: ReviewBody) -> dict:
    return await _update(workflow_id, "review_screening", Review(**body.model_dump()))


@app.post("/api/candidates/{workflow_id}/decision")
async def decision(workflow_id: str, body: ReviewBody) -> dict:
    return await _update(workflow_id, "hiring_decision", Review(**body.model_dump()))


class OfferApprovalBody(BaseModel):
    approve: bool
    salary: int = 0
    start_date: str = ""
    by: str
    note: str = ""


@app.post("/api/candidates/{workflow_id}/offer-approval")
async def offer_approval(workflow_id: str, body: OfferApprovalBody) -> dict:
    return await _update(workflow_id, "approve_offer", OfferApproval(**body.model_dump()))


class SlotBody(BaseModel):
    slot: str = ""
    reschedule: bool = False
    message: str = ""


@app.post("/api/candidates/{workflow_id}/slot")
async def choose_slot(workflow_id: str, body: SlotBody) -> dict:
    await client().get_workflow_handle(workflow_id).signal("reply_slot", SlotReply(**body.model_dump()))
    return {"ok": True}


class OfferReplyBody(BaseModel):
    decision: str = Field(pattern="^(accept|decline|counter)$")
    counter_salary: int | None = None
    message: str = ""


@app.post("/api/candidates/{workflow_id}/offer-reply")
async def offer_reply(workflow_id: str, body: OfferReplyBody) -> dict:
    await client().get_workflow_handle(workflow_id).signal("reply_offer", OfferReply(**body.model_dump()))
    return {"ok": True}


@app.post("/api/candidates/{workflow_id}/withdraw")
async def withdraw(workflow_id: str) -> dict:
    await client().get_workflow_handle(workflow_id).cancel()
    return {"ok": True}


class FeedbackBody(BaseModel):
    interviewer: str
    rating: int = Field(ge=1, le=5)
    recommendation: str = Field(pattern="^(hire|no_hire)$")
    notes: str = Field(min_length=5, max_length=4000)


@app.post("/api/interviews/{workflow_id}/feedback")
async def feedback(workflow_id: str, body: FeedbackBody) -> dict:
    await client().get_workflow_handle(workflow_id).signal("submit_feedback", Feedback(**body.model_dump()))
    return {"ok": True}


# ---------- simulated inbox, ops ----------


@app.get("/api/inbox")
async def inbox(to: str | None = None) -> dict:
    with db.connect() as conn:
        people = [r["to_addr"] for r in conn.execute(
            "SELECT to_addr, MAX(id) AS last FROM emails GROUP BY to_addr ORDER BY last DESC")]
        query = "SELECT * FROM emails" + (" WHERE to_addr = ?" if to else "") + " ORDER BY id DESC LIMIT 200"
        rows = conn.execute(query, (to,) if to else ()).fetchall()
    emails = [{**dict(r), "action": json.loads(r["action"]) if r["action"] else None} for r in rows]
    return {"people": people, "emails": emails}


@app.get("/api/audit")
async def audit() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 100").fetchall()
    return [{**dict(r), "detail": json.loads(r["detail"]) if r["detail"] else None} for r in rows]


@app.get("/api/faults")
async def faults() -> list[dict]:
    return db.list_faults()


class FaultBody(BaseModel):
    enabled: bool


@app.post("/api/faults/{name}")
async def set_fault(name: str, body: FaultBody) -> dict:
    try:
        db.set_fault(name, body.enabled)
    except KeyError as exc:
        raise HTTPException(404, "Unknown fault") from exc
    return {"ok": True}


@app.get("/api/schedules")
async def schedules() -> list[dict]:
    found = []
    async for s in await client().list_schedules():
        found.append({"id": s.id,
                      "next": [t.isoformat() for t in (s.info.next_action_times[:1] if s.info else [])],
                      "paused": bool(s.schedule and s.schedule.state and s.schedule.state.paused)})
    return found


@app.post("/api/schedules/{schedule_id}/trigger")
async def trigger(schedule_id: str) -> dict:
    await client().get_schedule_handle(schedule_id).trigger()
    return {"ok": True}


@app.get("/api/config")
async def config() -> dict:
    s = get_settings()
    return {"temporal_ui": "http://localhost:8233", "namespace": s.namespace,
            "seconds_per_day": s.seconds_per_day, "use_nexus": s.use_nexus}


# ---------- codec server for the Temporal UI ----------


async def _codec(request: Request, encode: bool) -> JSONResponse:
    codec = EncryptionCodec(get_settings().encryption_key)
    payloads = json_format.Parse(await request.body(), Payloads())
    result = await (codec.encode if encode else codec.decode)(payloads.payloads)
    return JSONResponse(json_format.MessageToDict(Payloads(payloads=result)))


@app.post("/codec/encode")
async def codec_encode(request: Request) -> JSONResponse:
    return await _codec(request, True)


@app.post("/codec/decode")
async def codec_decode(request: Request) -> JSONResponse:
    return await _codec(request, False)


# ---------- web app ----------

app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


def main() -> None:
    uvicorn.run("hireflow.api.app:app", host="127.0.0.1", port=8000)
