"""One candidate's whole hiring journey, from application to first day.

This workflow can run for weeks. It waits for people with durable timers, takes their decisions
through Updates (which validate and answer) and Signals (fire and forget), runs agents and checks
in parallel, and reports its progress through a Query and search attributes. Humans make every
decision; the agents only prepare and recommend.
"""

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.exceptions import ActivityError, ApplicationError

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services, temporal_ops
    from hireflow.agents import prompts
    from hireflow.agents.runtime import Tool, ask_json, run_agent
    from hireflow.shared import (
        NEXUS_ENDPOINT,
        SA_SCORE,
        SA_STAGE,
        ApplicationReceipt,
        CandidateEvent,
        CandidateInput,
        CandidateStatus,
        CheckRequest,
        CheckResult,
        Feedback,
        HistoryEntry,
        InterviewInput,
        JobSpec,
        OfferApproval,
        OfferReply,
        OnboardingInput,
        Review,
        ScreeningResult,
        SlotReply,
        Stage,
    )
    from hireflow.workflows.checks import BackgroundCheckService

from hireflow.workflows.common import call, clamp, send_email, wait_with_reminder
from hireflow.workflows.interview import InterviewWorkflow
from hireflow.workflows.onboarding import OnboardingWorkflow

MAX_COUNTER_OFFERS = 2


@workflow.defn
class CandidateWorkflow:
    @workflow.init
    def __init__(self, data: CandidateInput) -> None:
        # @workflow.init runs before any handler, so the Update sent with Update-With-Start
        # always finds these fields.
        self.data = data
        self.app = data.application
        self.spec: JobSpec | None = None
        self.stage = Stage.APPLIED
        self.waiting_for = ""
        self.history: list[HistoryEntry] = []
        self.registrations = 0
        self.screening: ScreeningResult | None = None
        self.screening_review: Review | None = None
        self.proposed_slots: list[str] = []
        self.slot_reply: SlotReply | None = None
        self.slot = ""
        self.bookings: list[str] = []
        self.feedback: list[Feedback] = []
        self.feedback_summary = ""
        self.decision: Review | None = None
        self.checks: list[CheckResult] = []
        self.offer_approval: OfferApproval | None = None
        self.offer_reply: OfferReply | None = None
        self.offer_salary: int | None = None
        self.offer_start_date = ""

    # ------------------------------------------------------------------ main flow

    @workflow.run
    async def run(self, data: CandidateInput) -> str:
        try:
            return await self._hire()
        except asyncio.CancelledError:
            # Cancelled from outside: the candidate withdrew or the job closed. Clean up with
            # activities (still allowed after a cancellation), then let the cancellation finish.
            await self._clean_up_after_cancel()
            raise

    async def _hire(self) -> str:
        self.spec = await call(services.get_job_spec, self.app.job_id)
        spec = self.spec
        await self._stage(Stage.SCREENING)
        await send_email(self.app.email, f"We received your application: {spec.title}",
                         f"Hi {self.app.name},\n\nThank you for applying for {spec.title}. "
                         "We will get back to you soon.\n\nLinked Matrix hiring team")

        # 1. Screening ------------------------------------------------------------
        cv = self.app.cv_text
        # Versioning with a patch: workflows started before this change replay the old path
        # (screen the raw CV); new ones remove personal details before the AI sees the CV.
        if workflow.patched("anonymize-cv-before-screening"):
            cv = await call(services.anonymize_cv, self.app.name, self.app.cv_text)
        rubric = "\n".join(f"- {r}" for r in spec.rubric)
        result = await ask_json(
            "screening", prompts.SCREENING_AGENT,
            f"Job: {spec.title}\n\nDescription:\n{spec.description}\n\nRubric:\n{rubric}\n\n"
            f"CV:\n{cv[:8000]}",
        )
        self.screening = ScreeningResult(
            score=clamp(result.get("score"), 0, 100, 0),
            recommendation=str(result.get("recommendation", "hold")),
            strengths=[str(s) for s in result.get("strengths", [])][:6],
            concerns=[str(s) for s in result.get("concerns", [])][:6],
            summary=str(result.get("summary", "")),
        )
        workflow.upsert_search_attributes([SA_SCORE.value_set(self.screening.score)])

        me = workflow.info().workflow_id
        review_action = {"type": "review_screening", "workflow_id": me, "candidate": self.app.name}

        async def remind_recruiter() -> None:
            await send_email(spec.recruiter, f"Reminder: review {self.app.name}",
                             "This candidate is still waiting for your screening review.",
                             action=review_action)

        # The stage changes before the email goes out, so an answer can never arrive early.
        await self._stage(Stage.AWAITING_SCREENING_REVIEW, f"recruiter ({spec.recruiter})")
        await send_email(
            spec.recruiter, f"Screening review: {self.app.name} ({self.screening.score:.0f}/100)",
            self._screening_text(), action=review_action,
        )
        reviewed = await wait_with_reminder(
            lambda: self.screening_review is not None,
            self.data.timing.review_reminder, self.data.timing.review_timeout, remind_recruiter,
        )
        if not reviewed:
            # Nobody reviewed in time: escalate to the hiring manager and keep waiting.
            await send_email(spec.hiring_manager, f"Escalation: {self.app.name} is waiting",
                             f"{spec.recruiter} has not reviewed this candidate in time.\n\n"
                             + self._screening_text(), action=review_action)
            await self._stage(Stage.AWAITING_SCREENING_REVIEW,
                              f"hiring manager ({spec.hiring_manager}), escalated")
            await workflow.wait_condition(lambda: self.screening_review is not None)
        await call(services.mark_emails_done, me, "review_screening")
        assert self.screening_review is not None
        if not self.screening_review.approve:
            return await self._reject("the screening review")

        # 2. Scheduling -----------------------------------------------------------
        note = ""
        while True:
            await self._stage(Stage.SCHEDULING)
            self.slot_reply = None
            self.proposed_slots = await self._propose_slots(note)
            slot_action = {"type": "choose_slot", "workflow_id": me, "slots": self.proposed_slots}

            async def remind_candidate() -> None:
                await send_email(self.app.email, "Reminder: please choose an interview time",
                                 "Please pick one of the proposed times, or ask for others.",
                                 action=slot_action)

            replied = await wait_with_reminder(
                lambda: self.slot_reply is not None,
                self.data.timing.reply_reminder, self.data.timing.reply_timeout,
                remind_candidate,
            )
            await call(services.mark_emails_done, me, "choose_slot")
            if not replied or self.slot_reply is None:
                await send_email(spec.recruiter, f"No reply from {self.app.name}",
                                 "The candidate did not choose an interview time, so the "
                                 "application was closed.")
                await self._stage(Stage.NO_RESPONSE)
                return Stage.NO_RESPONSE.value
            reply = self.slot_reply
            if reply.reschedule or reply.slot not in self.proposed_slots:
                note = reply.message or "The candidate asked for other times."
                continue
            if await self._book_panel(reply.slot):
                self.slot = reply.slot
                break
            note = f"{reply.slot} is no longer available for the whole panel; offer new times."
            await send_email(self.app.email, "Sorry, that time is no longer available",
                             "One of the interviewers is no longer free then. We will send you "
                             "new times right away.")

        # 3. Interviews: one child workflow per interviewer, all in parallel ----------
        await send_email(self.app.email, f"Interview confirmed: {self.slot.replace('T', ' ')}",
                         f"Hi {self.app.name},\n\nYour interview for {spec.title} is confirmed "
                         f"for {self.slot.replace('T', ' at ')} with {len(spec.interviewers)} "
                         "people from the team.\n\nGood luck!")
        await self._stage(Stage.INTERVIEWS, "interviewer feedback")
        self.feedback = list(await asyncio.gather(*[
            workflow.execute_child_workflow(
                InterviewWorkflow.run,
                InterviewInput(
                    candidate_id=me, candidate_name=self.app.name, job_title=spec.title,
                    interviewer=interviewer, slot=self.slot, cv_text=cv, rubric=spec.rubric,
                    timing=self.data.timing,
                ),
                id=f"{me}-interview-{n}",
                static_summary=f"{interviewer} interviews {self.app.name}",
            )
            for n, interviewer in enumerate(spec.interviewers, 1)
        ]))

        # 4. Decision ----------------------------------------------------------------
        given = [f for f in self.feedback if f.rating > 0]
        feedback_text = "\n\n".join(
            f"{f.interviewer}: rating {f.rating}/5, {f.recommendation}\n{f.notes}" for f in given
        ) or "No interviewer submitted feedback."
        summary = await ask_json(
            "feedback", prompts.FEEDBACK_AGENT,
            f"Role: {spec.title}\nRubric:\n{rubric}\n\nFeedback:\n{feedback_text}",
        )
        self.feedback_summary = (
            f"{summary.get('summary', '')}\n\nAI recommendation: {summary.get('recommendation', '?')}"
            + ("\nRisks: " + "; ".join(map(str, summary.get("risks", []))) if summary.get("risks") else "")
            + ("\nCheck before an offer: " + "; ".join(map(str, summary.get("follow_ups", [])))
               if summary.get("follow_ups") else "")
        )
        decision_action = {"type": "hiring_decision", "workflow_id": me, "candidate": self.app.name}
        await self._stage(Stage.AWAITING_DECISION, f"hiring manager ({spec.hiring_manager})")
        await send_email(spec.hiring_manager, f"Hiring decision needed: {self.app.name}",
                         f"{self.feedback_summary}\n\nInterviewer feedback:\n{feedback_text}",
                         action=decision_action)
        await workflow.wait_condition(lambda: self.decision is not None)  # as long as it takes
        await call(services.mark_emails_done, me, "hiring_decision")
        assert self.decision is not None
        if not self.decision.approve:
            return await self._reject("the interviews")

        # 5. Checks, in parallel: background (via Nexus, another namespace), references and
        #    right to work (activities) ------------------------------------------------
        await self._stage(Stage.CHECKS)
        self.checks = list(await asyncio.gather(
            self._background_check(),
            call(services.run_check, CheckRequest(me, self.app.name, "references"),
                 timeout=60, heartbeat=5),
            call(services.run_check, CheckRequest(me, self.app.name, "right_to_work"),
                 timeout=60, heartbeat=5),
        ))

        # 6. Offer --------------------------------------------------------------------
        offer = await ask_json(
            "offer", prompts.OFFER_AGENT,
            f"Candidate: {self.app.name}\nRole: {spec.title}\nSalary band: {spec.salary_min}-"
            f"{spec.salary_max} {spec.currency}\nInterview summary: {self.feedback_summary}",
        )
        suggested = int(clamp(offer.get("suggested_salary"), spec.salary_min, spec.salary_max,
                              (spec.salary_min + spec.salary_max) / 2))
        letter = str(offer.get("letter", ""))
        approval = await self._ask_offer_approval(suggested, str(offer.get("reasoning", "")))
        if not approval.approve:
            return await self._reject("the offer review")
        self.offer_salary, self.offer_start_date = approval.salary, approval.start_date
        await self._send_offer(letter)

        counters = 0
        while True:
            offer_action = {"type": "offer_reply", "workflow_id": me, "salary": self.offer_salary}

            async def remind_offer() -> None:
                await send_email(self.app.email, "Reminder: your offer expires soon",
                                 "Please accept, decline or reply to the offer.",
                                 action=offer_action)

            answered = await wait_with_reminder(
                lambda: self.offer_reply is not None,
                self.data.timing.offer_reminder, self.data.timing.offer_expiry, remind_offer,
            )
            await call(services.mark_emails_done, me, "offer_reply")
            if not answered or self.offer_reply is None:
                await send_email(spec.recruiter, f"Offer expired: {self.app.name}",
                                 "The candidate did not answer the offer in time.")
                await self._stage(Stage.NO_RESPONSE)
                return Stage.NO_RESPONSE.value
            reply = self.offer_reply
            if reply.decision == "accept":
                break
            if reply.decision == "decline" or counters >= MAX_COUNTER_OFFERS:
                await send_email(spec.recruiter, f"Offer declined: {self.app.name}",
                                 f"Message from the candidate: {reply.message or '(none)'}")
                await self._stage(Stage.OFFER_DECLINED)
                return Stage.OFFER_DECLINED.value
            counters += 1
            counter = await ask_json(
                "offer", prompts.COUNTER_AGENT,
                f"Candidate: {self.app.name}\nCurrent offer: {self.offer_salary} {spec.currency}\n"
                f"Counter-offer: {reply.counter_salary}\nMessage: {reply.message}\n"
                f"Salary band: {spec.salary_min}-{spec.salary_max} {spec.currency}",
            )
            new_salary = int(clamp(counter.get("suggested_salary"), spec.salary_min,
                                   spec.salary_max, self.offer_salary or spec.salary_min))
            approval = await self._ask_offer_approval(
                new_salary, f"Counter-offer {reply.counter_salary}. {counter.get('reasoning', '')}")
            if approval.approve:
                self.offer_salary, self.offer_start_date = approval.salary, approval.start_date
                await self._send_offer(str(counter.get("letter", "")))
            else:
                self.offer_reply = None
                await self._stage(Stage.OFFER_SENT, "candidate to answer the offer")
                await send_email(self.app.email, "About your counter-offer",
                                 "We are not able to change the offer, but it stays open for "
                                 "you.", action=offer_action)

        # 7. Onboarding: a saga in a child workflow ----------------------------------
        await self._stage(Stage.ONBOARDING)
        onboarding = await workflow.execute_child_workflow(
            OnboardingWorkflow.run,
            OnboardingInput(me, self.app.name, self.app.email, spec.title,
                            self.offer_start_date, spec.hiring_manager),
            id=f"{me}-onboarding",
        )
        if not onboarding.completed:
            await send_email(
                spec.recruiter, f"Onboarding failed: {self.app.name}",
                f"Error: {onboarding.error}\nUndone: {', '.join(onboarding.compensated) or '-'}\n"
                "Please fix the problem and onboard the new hire by hand.")
            await self._stage(Stage.ONBOARDING_FAILED)
            return Stage.ONBOARDING_FAILED.value
        await send_email(self.app.email, f"Welcome to Linked Matrix, {self.app.name}!",
                         f"Your work email is {onboarding.work_email}. Your laptop is on its way "
                         f"and you start on {self.offer_start_date}. See you soon!")
        await self._stage(Stage.HIRED)
        return Stage.HIRED.value

    # ------------------------------------------------------------------ steps

    async def _propose_slots(self, note: str) -> list[str]:
        """The scheduler agent uses the calendar as a tool. Only slots that the tool really
        returned are accepted, so the model cannot invent a time."""
        assert self.spec is not None
        spec = self.spec
        offered: list[str] = []
        today = workflow.now().date().isoformat()

        async def free_slots(args: dict) -> list[str]:
            slots = await call(services.get_free_slots, spec.interviewers,
                               str(args.get("from_date") or today),
                               int(clamp(args.get("days"), 1, 10, 5)))
            offered.extend(slots)
            return slots

        tool = Tool(
            "get_free_slots",
            "Times (ISO, local) when every interviewer on the panel is free.",
            {"type": "object", "properties": {
                "from_date": {"type": "string", "description": "YYYY-MM-DD, search after it"},
                "days": {"type": "integer", "description": "How many working days to search"},
            }, "required": ["from_date"]},
            free_slots,
        )
        result = await run_agent(
            "scheduler", prompts.SCHEDULER_AGENT,
            f"Today is {today}. Candidate: {self.app.name}. Role: {spec.title}. Interview panel: "
            f"{', '.join(spec.interviewers)}. Interview length: 1 hour."
            + (f"\nNote: {note}" if note else ""),
            [tool],
        )
        slots = [s for s in result.get("slots", []) if s in offered][:3]
        if not slots:
            slots = (offered or await call(services.get_free_slots, spec.interviewers, today, 5))[:3]
        self.proposed_slots = slots
        await self._stage(Stage.AWAITING_SLOT, "candidate to choose a time")
        await send_email(
            self.app.email,
            str(result.get("email_subject") or f"Interview invitation: {spec.title}"),
            str(result.get("email_body") or "Please choose one of these times."),
            action={"type": "choose_slot", "workflow_id": workflow.info().workflow_id,
                    "slots": slots},
        )
        return slots

    async def _book_panel(self, slot: str) -> bool:
        """A small saga: book every interviewer; if one booking fails, cancel the others."""
        assert self.spec is not None
        booked: list[str] = []
        try:
            for interviewer in self.spec.interviewers:
                booked.append(await call(services.book_interview,
                                         workflow.info().workflow_id, interviewer, slot))
        except ActivityError as exc:
            workflow.logger.info("Booking failed (%s); cancelling %d bookings", exc.cause, len(booked))
            for booking in reversed(booked):
                await call(services.cancel_booking, booking)
            return False
        self.bookings = booked
        return True

    async def _background_check(self) -> CheckResult:
        request = CheckRequest(workflow.info().workflow_id, self.app.name, "background")
        if not self.data.use_nexus:
            return await call(services.run_check, request, timeout=60, heartbeat=5)
        client = workflow.create_nexus_client(service=BackgroundCheckService,
                                              endpoint=NEXUS_ENDPOINT)
        return await client.execute_operation(
            BackgroundCheckService.run_check, request,
            schedule_to_close_timeout=timedelta(minutes=10),
        )

    async def _ask_offer_approval(self, salary: int, reasoning: str) -> OfferApproval:
        assert self.spec is not None
        me = workflow.info().workflow_id
        self.offer_approval = None
        checks = "\n".join(f"- {c.kind}: {'passed' if c.passed else 'NEEDS REVIEW'} ({c.details})"
                           for c in self.checks)
        await self._stage(Stage.AWAITING_OFFER_APPROVAL, f"hiring manager ({self.spec.hiring_manager})")
        await send_email(
            self.spec.hiring_manager, f"Approve offer: {self.app.name}",
            f"Suggested salary: {salary} {self.spec.currency} (band {self.spec.salary_min}-"
            f"{self.spec.salary_max}).\nWhy: {reasoning}\n\nChecks:\n{checks or '-'}",
            action={"type": "approve_offer", "workflow_id": me, "candidate": self.app.name,
                    "salary": salary, "salary_min": self.spec.salary_min,
                    "salary_max": self.spec.salary_max},
        )
        await workflow.wait_condition(lambda: self.offer_approval is not None)
        await call(services.mark_emails_done, me, "approve_offer")
        assert self.offer_approval is not None
        return self.offer_approval

    async def _send_offer(self, letter: str) -> None:
        assert self.spec is not None
        self.offer_reply = None
        await self._stage(Stage.OFFER_SENT, "candidate to answer the offer")
        await send_email(
            self.app.email, f"Your offer: {self.spec.title} at Linked Matrix",
            f"{letter}\n\nSalary: {self.offer_salary} {self.spec.currency} a year\n"
            f"Start date: {self.offer_start_date}",
            action={"type": "offer_reply", "workflow_id": workflow.info().workflow_id,
                    "salary": self.offer_salary},
        )

    async def _reject(self, after: str) -> str:
        email = await ask_json(
            "comms", prompts.COMMS_AGENT,
            f"Purpose: tell {self.app.name} that we will not continue with their application "
            f"for {self.spec.title if self.spec else 'the role'} after {after}.",
            fast=True,
        )
        await send_email(self.app.email, str(email.get("subject", "Your application")),
                         str(email.get("body", "")))
        await self._stage(Stage.REJECTED)
        return Stage.REJECTED.value

    async def _clean_up_after_cancel(self) -> None:
        for booking in self.bookings:
            await call(services.cancel_booking, booking)
        await send_email(self.app.email, "Your application was closed",
                         f"Hi {self.app.name},\n\nYour application has been closed. Thank you "
                         "for your interest in Linked Matrix.")
        await self._stage(Stage.WITHDRAWN)

    async def _stage(self, stage: Stage, waiting_for: str = "") -> None:
        self.stage, self.waiting_for = stage, waiting_for
        self._log(f"Stage: {stage.value}" + (f" (waiting for {waiting_for})" if waiting_for else ""))
        workflow.upsert_search_attributes([SA_STAGE.value_set(stage.value)])
        if self.spec is not None:
            await workflow.execute_activity(
                temporal_ops.notify_job,
                args=[self.spec, CandidateEvent(
                    workflow.info().workflow_id, self.app.name, stage.value,
                    self.screening.score if self.screening else None)],
                start_to_close_timeout=timedelta(seconds=30),
                summary=f"tell job: {stage.value}",
            )

    def _log(self, text: str) -> None:
        self.history.append(HistoryEntry(workflow.now().isoformat(timespec="seconds"), text))

    def _screening_text(self) -> str:
        s = self.screening
        if s is None:
            return ""
        return (f"Score: {s.score:.0f}/100 ({s.recommendation})\n{s.summary}\n\n"
                f"Strengths:\n" + "\n".join(f"- {x}" for x in s.strengths)
                + "\n\nConcerns:\n" + "\n".join(f"- {x}" for x in s.concerns))

    # ------------------------------------------------------------------ messages

    @workflow.update
    def register(self, email: str) -> ApplicationReceipt:
        """Sent with Update-With-Start. A second application from the same person to the same
        job reaches this same workflow and is reported as a duplicate."""
        self.registrations += 1
        if self.registrations > 1:
            self._log("Applied again (duplicate ignored)")
        return ApplicationReceipt(workflow.info().workflow_id, self.registrations > 1,
                                  self.stage.value)

    @workflow.update
    def review_screening(self, review: Review) -> str:
        self.screening_review = review
        self._log(f"Screening {'approved' if review.approve else 'rejected'} by {review.by}"
                  + (f": {review.note}" if review.note else ""))
        return "ok"

    @review_screening.validator
    def _validate_review(self, review: Review) -> None:
        if self.stage != Stage.AWAITING_SCREENING_REVIEW:
            raise ApplicationError(f"Not waiting for a screening review (stage: {self.stage})")
        if self.spec and review.by not in (self.spec.recruiter, self.spec.hiring_manager):
            raise ApplicationError("Only the recruiter or the hiring manager can review")

    @workflow.update
    def hiring_decision(self, review: Review) -> str:
        self.decision = review
        self._log(f"Hiring decision by {review.by}: {'hire' if review.approve else 'no hire'}"
                  + (f" ({review.note})" if review.note else ""))
        return "ok"

    @hiring_decision.validator
    def _validate_decision(self, review: Review) -> None:
        if self.stage != Stage.AWAITING_DECISION:
            raise ApplicationError(f"Not waiting for a hiring decision (stage: {self.stage})")
        if self.spec and review.by != self.spec.hiring_manager:
            raise ApplicationError("Only the hiring manager can make the hiring decision")

    @workflow.update
    def approve_offer(self, approval: OfferApproval) -> str:
        self.offer_approval = approval
        self._log(f"Offer {'approved' if approval.approve else 'rejected'} by {approval.by}"
                  + (f": {approval.salary}, start {approval.start_date}" if approval.approve else ""))
        return "ok"

    @approve_offer.validator
    def _validate_offer(self, approval: OfferApproval) -> None:
        """Validators run before the Update is accepted. A rejected Update leaves no trace in
        the history and the caller gets the error at once."""
        if self.stage != Stage.AWAITING_OFFER_APPROVAL or self.spec is None:
            raise ApplicationError(f"Not waiting for an offer approval (stage: {self.stage})")
        if approval.by != self.spec.hiring_manager:
            raise ApplicationError("Only the hiring manager can approve the offer")
        if approval.approve:
            if not self.spec.salary_min <= approval.salary <= self.spec.salary_max:
                raise ApplicationError(
                    f"Salary must be within the band {self.spec.salary_min}-{self.spec.salary_max}")
            if approval.start_date <= workflow.now().date().isoformat():
                raise ApplicationError("The start date must be in the future (YYYY-MM-DD)")

    @workflow.signal
    def reply_slot(self, reply: SlotReply) -> None:
        if self.stage == Stage.AWAITING_SLOT and self.slot_reply is None:
            self.slot_reply = reply
            self._log("Candidate asked for other times" if reply.reschedule
                      else f"Candidate chose {reply.slot}")

    @workflow.signal
    def reply_offer(self, reply: OfferReply) -> None:
        if self.stage == Stage.OFFER_SENT and self.offer_reply is None:
            self.offer_reply = reply
            self._log(f"Candidate answered the offer: {reply.decision}"
                      + (f" ({reply.counter_salary})" if reply.counter_salary else ""))

    @workflow.query
    def status(self) -> CandidateStatus:
        return CandidateStatus(
            candidate_id=workflow.info().workflow_id, job_id=self.app.job_id, name=self.app.name,
            email=self.app.email, stage=self.stage.value, waiting_for=self.waiting_for,
            screening=self.screening, slot=self.slot, proposed_slots=self.proposed_slots,
            feedback=self.feedback, feedback_summary=self.feedback_summary, checks=self.checks,
            offer_salary=self.offer_salary, offer_start_date=self.offer_start_date,
            history=self.history,
        )
