"""Workflows started by Temporal Schedules (see `hireflow-schedules`)."""

from collections import defaultdict
from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services, temporal_ops
    from hireflow.agents import prompts
    from hireflow.agents.runtime import ask_json

from hireflow.workflows.common import call, send_email

# Stages where the process waits for someone inside the company.
INTERNAL_WAITS = {"awaiting_screening_review": "recruiter", "awaiting_decision": "hiring_manager",
                  "awaiting_offer_approval": "hiring_manager"}


async def _open_candidates() -> list[dict]:
    return await workflow.execute_activity(
        temporal_ops.list_open_candidates, start_to_close_timeout=timedelta(seconds=30))


@workflow.defn
class PipelineDigestWorkflow:
    """Daily: the digest agent summarises each job's open pipeline for its recruiter."""

    @workflow.run
    async def run(self) -> int:
        candidates = await _open_candidates()
        by_job: dict[str, list[dict]] = defaultdict(list)
        for c in candidates:
            by_job[c["job_id"] or "?"].append(c)
        sent = 0
        for job_id, items in sorted(by_job.items()):
            spec = await call(services.get_job_spec, job_id)
            lines = "\n".join(f"- {c['workflow_id']}: {c['stage']}, open {c['days_open']} days"
                              for c in items)
            digest = await ask_json("digest", prompts.DIGEST_AGENT,
                                    f"Job: {spec.title}\nOpen candidates:\n{lines}", fast=True)
            await send_email(spec.recruiter, str(digest.get("subject", f"Pipeline: {spec.title}")),
                             str(digest.get("body", lines)))
            sent += 1
        return sent


@workflow.defn
class SlaWatchWorkflow:
    """Hourly: tell people which candidates have waited for them too long."""

    @workflow.run
    async def run(self, max_days: float) -> int:
        candidates = await _open_candidates()
        late: dict[str, list[str]] = defaultdict(list)
        for c in candidates:
            role = INTERNAL_WAITS.get(c["stage"] or "")
            if role and (c["days_open"] or 0) > max_days:
                spec = await call(services.get_job_spec, c["job_id"])
                late[getattr(spec, role)].append(f"- {c['workflow_id']} ({c['stage']})")
        for person, items in late.items():
            await send_email(person, f"{len(items)} candidates are waiting for you",
                             "These candidates have waited longer than agreed:\n" + "\n".join(items))
        return sum(len(v) for v in late.values())
