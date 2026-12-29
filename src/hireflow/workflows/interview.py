"""One interviewer's part of the interview: a child workflow per interviewer.

The candidate workflow starts one of these for every interviewer and waits for all of them in
parallel. Each one prepares an interview kit, then waits (for days, if needed) for feedback.
"""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services
    from hireflow.agents import prompts
    from hireflow.agents.runtime import ask_json
    from hireflow.shared import Feedback, InterviewInput

from hireflow.workflows.common import call, send_email, wait_with_reminder


@workflow.defn
class InterviewWorkflow:
    def __init__(self) -> None:
        self.feedback: Feedback | None = None
        self.questions: list[dict] = []

    @workflow.run
    async def run(self, data: InterviewInput) -> Feedback:
        rubric = "\n".join(f"- {r}" for r in data.rubric)
        kit = await ask_json(
            "interview_kit", prompts.INTERVIEW_KIT_AGENT,
            f"Role: {data.job_title}\nInterviewer: {data.interviewer}\nRubric:\n{rubric}\n\n"
            f"CV:\n{data.cv_text[:6000]}",
        )
        self.questions = [q for q in kit.get("questions", []) if isinstance(q, dict)][:6]
        lines = "\n".join(
            f"{n}. {q.get('question', '')}\n   Look for: {q.get('looks_for', '')}"
            for n, q in enumerate(self.questions, 1)
        )
        me = workflow.info().workflow_id
        await send_email(
            data.interviewer,
            f"Interview kit: {data.candidate_name} for {data.job_title} ({data.slot})",
            f"You are interviewing {data.candidate_name} on {data.slot.replace('T', ' at ')}.\n\n"
            f"Suggested questions:\n{lines}\n\nPlease submit your feedback after the interview.",
            action={"type": "submit_feedback", "workflow_id": me, "interviewer": data.interviewer,
                    "candidate": data.candidate_name},
        )

        async def remind() -> None:
            await send_email(
                data.interviewer, f"Reminder: feedback for {data.candidate_name}",
                "The hiring manager is waiting for your interview feedback.",
                action={"type": "submit_feedback", "workflow_id": me,
                        "interviewer": data.interviewer, "candidate": data.candidate_name},
            )

        got = await wait_with_reminder(lambda: self.feedback is not None,
                                       data.timing.feedback_reminder,
                                       data.timing.feedback_timeout, remind)
        await call(services.mark_emails_done, me, "submit_feedback")
        if not got or self.feedback is None:
            return Feedback(data.interviewer, 0, "no_feedback", "No feedback was submitted in time.")
        return self.feedback

    @workflow.signal
    def submit_feedback(self, feedback: Feedback) -> None:
        if self.feedback is None and 1 <= feedback.rating <= 5:
            self.feedback = feedback

    @workflow.query
    def kit(self) -> list[dict]:
        return self.questions
