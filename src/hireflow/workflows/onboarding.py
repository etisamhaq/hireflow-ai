"""Onboarding as a saga: every step has an undo step.

Temporal has no distributed transactions. Instead, the workflow remembers what it has done
(durably), and if a later step fails it runs the undo steps in reverse order. Even if the worker
crashes halfway through the undo, it continues where it stopped.
"""

from temporalio import workflow
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services
    from hireflow.shared import OnboardingInput, OnboardingResult

from hireflow.workflows.common import call


@workflow.defn
class OnboardingWorkflow:
    @workflow.run
    async def run(self, data: OnboardingInput) -> OnboardingResult:
        undo: list[tuple[str, object, str]] = []
        try:
            work_email = await call(services.create_work_email, data)
            undo.append(("delete_work_email", work_email, "work email"))

            await call(services.create_hr_record, data)
            undo.append(("delete_hr_record", data.candidate_id, "HR record"))

            order_id = await call(services.order_laptop, data)
            undo.append(("cancel_laptop", order_id, "laptop order"))
            return OnboardingResult(completed=True, work_email=work_email)
        except ActivityError as exc:
            reason = str(exc.cause) if exc.cause else str(exc)
            workflow.logger.warning("Onboarding failed (%s); undoing %d steps", reason, len(undo))
            undone: list[str] = []
            for name, argument, label in reversed(undo):
                await call(getattr(services, name), argument, summary=f"undo {label}")
                undone.append(label)
            return OnboardingResult(completed=False, error=reason, compensated=undone)
