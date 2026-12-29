"""Activities that call Temporal itself, through the worker's client.

A workflow cannot list other workflows, or Signal-With-Start / Update-With-Start them. An
activity can, with `activity.client()`.
"""

import hashlib
from datetime import UTC, datetime, timedelta

from temporalio import activity
from temporalio.client import WithStartWorkflowOperation, WorkflowUpdateStage
from temporalio.common import SearchAttributePair, TypedSearchAttributes, WorkflowIDConflictPolicy

from hireflow.config import get_settings
from hireflow.shared import (
    SA_JOB_ID,
    SA_STAGE,
    Application,
    ApplicationReceipt,
    CandidateEvent,
    CandidateInput,
    JobSpec,
    JobState,
    Stage,
    Timing,
)


def candidate_id_for(job_id: str, email: str) -> str:
    """The same person applying twice to the same job gets the same workflow ID."""
    digest = hashlib.sha256(email.strip().lower().encode()).hexdigest()[:10]
    return f"cand-{job_id}-{digest}"


def job_workflow_id(job_id: str) -> str:
    return f"job-{job_id}"


async def submit_application_with_client(
    client, app: Application, timing: Timing, use_nexus: bool
) -> ApplicationReceipt:
    """Update-With-Start: start the candidate's workflow if it does not exist yet, and in the
    same call send the `register` Update, whose result tells us if this is a duplicate."""
    s = get_settings()
    start = WithStartWorkflowOperation(
        "CandidateWorkflow",
        CandidateInput(application=app, timing=timing, use_nexus=use_nexus),
        id=app.candidate_id,
        task_queue=s.task_queue,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        search_attributes=TypedSearchAttributes([
            SearchAttributePair(SA_JOB_ID, app.job_id),
            SearchAttributePair(SA_STAGE, Stage.APPLIED.value),
        ]),
        static_summary=f"{app.name} for {app.job_id}",
    )
    handle = await client.start_update_with_start_workflow(
        "register", app.email,
        start_workflow_operation=start,
        wait_for_stage=WorkflowUpdateStage.COMPLETED,
        result_type=ApplicationReceipt,
    )
    return await handle.result()


@activity.defn
async def submit_application(app: Application, timing: Timing, use_nexus: bool
                             ) -> ApplicationReceipt:
    return await submit_application_with_client(activity.client(), app, timing, use_nexus)


@activity.defn
async def notify_job(spec: JobSpec, event: CandidateEvent) -> None:
    """Signal-With-Start: deliver the event to the job's entity workflow, starting it first if
    it is not running (for example if it was closed, or after a reset)."""
    s = get_settings()
    await activity.client().start_workflow(
        "JobWorkflow",
        JobState(spec=spec),
        id=job_workflow_id(spec.job_id),
        task_queue=s.task_queue,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        start_signal="candidate_event",
        start_signal_args=[event],
        search_attributes=TypedSearchAttributes([SearchAttributePair(SA_JOB_ID, spec.job_id)]),
    )


@activity.defn
async def list_open_candidates() -> list[dict]:
    """Visibility query over our custom search attributes."""
    finals = ", ".join(f"'{s.value}'" for s in (
        Stage.HIRED, Stage.REJECTED, Stage.WITHDRAWN, Stage.NO_RESPONSE,
        Stage.OFFER_DECLINED, Stage.ONBOARDING_FAILED))
    query = (f"WorkflowType = 'CandidateWorkflow' AND ExecutionStatus = 'Running'"
             f" AND HireflowStage NOT IN ({finals})")
    found: list[dict] = []
    async for wf in activity.client().list_workflows(query, limit=500):
        attrs = wf.typed_search_attributes
        found.append({
            "workflow_id": wf.id,
            "job_id": attrs.get(SA_JOB_ID),
            "stage": attrs.get(SA_STAGE),
            "started": wf.start_time.isoformat() if wf.start_time else None,
            "days_open": round(
                (datetime.now(UTC) - wf.start_time) / timedelta(seconds=get_settings().seconds_per_day), 1
            ) if wf.start_time else None,
        })
    return found


ALL = [submit_application, notify_job, list_open_candidates]
