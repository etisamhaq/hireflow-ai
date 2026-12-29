"""CandidateWorkflow tests on the time-skipping server, with fake activities."""

import asyncio
from contextlib import AsyncExitStack

import pytest
from temporalio.client import WorkflowFailureError, WorkflowHandle, WorkflowUpdateFailedError
from temporalio.exceptions import CancelledError
from temporalio.worker import Replayer

from hireflow.shared import (
    Application,
    CandidateInput,
    CandidateStatus,
    Feedback,
    OfferApproval,
    OfferReply,
    Review,
    SlotReply,
    TASK_QUEUE,
    Timing,
)
from hireflow.worker import WORKFLOWS
from hireflow.workflows.candidate import CandidateWorkflow
from tests import fakes
from tests.conftest import unique, workers

DAY = 86400.0
REAL_TIMING = Timing.from_days_scale(DAY)  # real days: only the time-skipping server makes this fast


async def start(env, workflow_id: str) -> WorkflowHandle:
    app = Application("test-job", workflow_id, "Sara Khan", "sara@x.test",
                      "Sara Khan, 5 years of Python and FastAPI.")
    return await env.client.start_workflow(
        CandidateWorkflow.run, CandidateInput(app, REAL_TIMING, use_nexus=False),
        id=workflow_id, task_queue=TASK_QUEUE,
    )


async def cancel_and_wait(handle: WorkflowHandle) -> None:
    """Cancel, then wait until the clean-up has finished, so nothing is left for the next test."""
    await handle.cancel()
    with pytest.raises(WorkflowFailureError):
        await handle.result()


async def wait_for(handle: WorkflowHandle, stage: str) -> CandidateStatus:
    for _ in range(200):
        status = await handle.query(CandidateWorkflow.status)
        if status.stage == stage:
            return status
        await asyncio.sleep(0.05)
    raise AssertionError(f"never reached {stage}, last stage {status.stage}")


async def run_to_offer(env, handle: WorkflowHandle) -> None:
    await wait_for(handle, "awaiting_screening_review")
    await handle.execute_update(CandidateWorkflow.review_screening, Review(True, fakes.SPEC.recruiter))
    status = await wait_for(handle, "awaiting_slot")
    await handle.signal(CandidateWorkflow.reply_slot, SlotReply(slot=status.proposed_slots[0]))
    await wait_for(handle, "interviews")
    for n, interviewer in enumerate(fakes.SPEC.interviewers, 1):
        child = env.client.get_workflow_handle(f"{handle.id}-interview-{n}")
        for _ in range(100):
            try:
                await child.signal("submit_feedback", Feedback(interviewer, 4, "hire", "Good"))
                break
            except Exception:
                await asyncio.sleep(0.05)
    await wait_for(handle, "awaiting_decision")
    await handle.execute_update(CandidateWorkflow.hiring_decision, Review(True, fakes.SPEC.hiring_manager))
    await wait_for(handle, "awaiting_offer_approval")
    await handle.execute_update(
        CandidateWorkflow.approve_offer, OfferApproval(75000, "2099-01-01", fakes.SPEC.hiring_manager))
    await wait_for(handle, "offer_sent")


async def test_happy_path_hires_the_candidate(env):
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        handle = await start(env, unique("cand"))
        await run_to_offer(env, handle)
        await handle.signal(CandidateWorkflow.reply_offer, OfferReply("accept"))
        assert await handle.result() == "hired"
        assert fakes.calls["onboarding"] == ["create_work_email", "create_hr_record", "order_laptop"]
        assert any("Welcome" in e.subject for e in fakes.emails())
        # The screening agent saw the anonymised CV (the patched path).
        assert "screening" in fakes.calls["llm_chat"]


async def test_validators_reject_bad_updates(env):
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        handle = await start(env, unique("cand"))
        await wait_for(handle, "awaiting_screening_review")
        with pytest.raises(WorkflowUpdateFailedError):
            await handle.execute_update(CandidateWorkflow.review_screening, Review(True, "someone@else"))
        with pytest.raises(WorkflowUpdateFailedError):  # wrong stage
            await handle.execute_update(CandidateWorkflow.hiring_decision, Review(True, fakes.SPEC.hiring_manager))
        await cancel_and_wait(handle)


async def test_no_reply_closes_after_three_days(env):
    """The candidate never answers: a reminder after 2 days, then closed after 3. The test
    server skips the days, so this runs in well under a second."""
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        handle = await start(env, unique("cand"))
        await wait_for(handle, "awaiting_screening_review")
        await handle.execute_update(CandidateWorkflow.review_screening, Review(True, fakes.SPEC.recruiter))
        await wait_for(handle, "awaiting_slot")
        assert await handle.result() == "no_response"
        subjects = [e.subject for e in fakes.emails()]
        assert "Reminder: please choose an interview time" in subjects
        assert any(s.startswith("No reply from") for s in subjects)


async def test_failed_booking_cancels_the_others(env):
    """Saga: the second interviewer's booking fails, so the first booking is cancelled and the
    candidate gets new times."""
    fakes.fail.add("book_second")
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        handle = await start(env, unique("cand"))
        await wait_for(handle, "awaiting_screening_review")
        await handle.execute_update(CandidateWorkflow.review_screening, Review(True, fakes.SPEC.recruiter))
        first = await wait_for(handle, "awaiting_slot")
        await handle.signal(CandidateWorkflow.reply_slot, SlotReply(slot=first.proposed_slots[0]))
        for _ in range(100):
            if fakes.calls["cancel_booking"]:
                break
            await asyncio.sleep(0.05)
        assert fakes.calls["cancel_booking"] == [f"ana@x.test|{first.proposed_slots[0]}"]
        second = await wait_for(handle, "awaiting_slot")
        texts = [h.text for h in second.history]
        assert texts.count("Stage: awaiting_slot (waiting for candidate to choose a time)") == 2
        assert not second.slot  # nothing booked; the candidate is asked again
        await cancel_and_wait(handle)


async def test_cancel_runs_clean_up(env):
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        handle = await start(env, unique("cand"))
        await wait_for(handle, "awaiting_screening_review")
        await handle.cancel()
        with pytest.raises(WorkflowFailureError) as err:
            await handle.result()
        assert isinstance(err.value.cause, CancelledError)
        assert any(e.subject == "Your application was closed" for e in fakes.emails())
        assert fakes.calls["notify_job"][-1].stage == "withdrawn"


async def test_replay_is_deterministic(env):
    """Run a full hire, then replay its history against the current code. If someone changes
    the workflow in a way that breaks running workflows, this fails (add a patch instead)."""
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        handle = await start(env, unique("cand"))
        await run_to_offer(env, handle)
        await handle.signal(CandidateWorkflow.reply_offer, OfferReply("accept"))
        await handle.result()
        history = await handle.fetch_history()
    await Replayer(workflows=WORKFLOWS).replay_workflow(history)
