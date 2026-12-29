"""One long-lived workflow per job opening: the Entity Workflow pattern.

It prepares the job (the job agent writes the description and the screening rubric), then lives
for as long as the job is open, collecting events from every candidate. An entity like this can
receive thousands of events, so it uses Continue-As-New to start a fresh run with its current
state before its event history grows too large.
"""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services
    from hireflow.agents import prompts
    from hireflow.agents.runtime import ask_json
    from hireflow.shared import (
        EARLY_STAGES,
        FINAL_STAGES,
        CandidateEvent,
        CandidateSummary,
        JobState,
        Stage,
    )

from hireflow.workflows.common import call

# Continue-As-New after this many events in one run. Small, so the demo shows it happening.
EVENTS_PER_RUN = 25


@workflow.defn
class JobWorkflow:
    @workflow.init
    def __init__(self, state: JobState) -> None:
        self.state = state
        self.events_this_run = 0
        self.close_requested = False

    @workflow.run
    async def run(self, state: JobState) -> str:
        spec = self.state.spec
        if not spec.description:
            result = await ask_json(
                "job", prompts.JOB_AGENT,
                f"Title: {spec.title}\nSalary band: {spec.salary_min}-{spec.salary_max} "
                f"{spec.currency}\nRecruiter notes:\n{spec.notes}",
            )
            spec.description = str(result.get("description", ""))
            spec.rubric = [str(r) for r in result.get("rubric", [])][:8] or [spec.notes]
            await call(services.save_job_spec, spec)

        while True:
            await workflow.wait_condition(
                lambda: self.close_requested
                or self.events_this_run >= EVENTS_PER_RUN
                or workflow.info().is_continue_as_new_suggested()
                or (not self.state.open and self._all_final())
            )
            if self.close_requested and self.state.open:
                await self._close()
            if not self.state.open and self._all_final():
                return f"closed with {len(self.state.candidates)} candidates"
            if self.events_this_run >= EVENTS_PER_RUN or workflow.info().is_continue_as_new_suggested():
                # Handlers must finish first: a half-processed signal would be lost.
                await workflow.wait_condition(workflow.all_handlers_finished)
                self.state.generation += 1
                workflow.continue_as_new(self.state)

    async def _close(self) -> None:
        """Close the job: cancel candidates who have not been interviewed yet."""
        self.state.open = False
        self.close_requested = False
        for summary in list(self.state.candidates.values()):
            if Stage(summary.stage) in EARLY_STAGES:
                handle = workflow.get_external_workflow_handle(summary.candidate_id)
                await handle.cancel()

    def _all_final(self) -> bool:
        return all(Stage(c.stage) in FINAL_STAGES for c in self.state.candidates.values())

    @workflow.signal
    def candidate_event(self, event: CandidateEvent) -> None:
        self.events_this_run += 1
        self.state.candidates[event.candidate_id] = CandidateSummary(
            event.candidate_id, event.name, event.stage, event.score)

    @workflow.signal
    def close_job(self) -> None:
        self.close_requested = True

    @workflow.query
    def summary(self) -> JobState:
        return self.state
