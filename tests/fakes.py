"""Fake activities for tests: same names as the real ones, no network, no database.

Workflows only know activities by name, so a test worker can swap every activity for a fake.
`calls` records what the workflows did; `fail` switches on failures.
"""

import json
from collections import defaultdict

from temporalio import activity
from temporalio.exceptions import ApplicationError

from hireflow.shared import (
    CandidateEvent,
    CheckRequest,
    CheckResult,
    Email,
    JobSpec,
    LLMRequest,
    LLMResponse,
    OnboardingInput,
)

SPEC = JobSpec(
    job_id="test-job", title="Backend Engineer", notes="Python", salary_min=60000,
    salary_max=90000, currency="USD", recruiter="rita@x.test", hiring_manager="hamid@x.test",
    interviewers=["ana@x.test", "bilal@x.test"], description="Build APIs.",
    rubric=["3+ years of Python", "FastAPI"],
)
SLOTS = ["2027-01-04T10:00", "2027-01-05T11:00", "2027-01-06T14:00", "2027-01-07T15:00"]

calls: dict[str, list] = defaultdict(list)
fail: set[str] = set()


def reset() -> None:
    calls.clear()
    fail.clear()


def emails() -> list[Email]:
    return calls["send_email"]


def _answer(request: LLMRequest) -> LLMResponse:
    def reply(content: dict | None = None, tool_calls: list | None = None) -> LLMResponse:
        return LLMResponse(json.dumps(content) if content else "", tool_calls or [], "fake", "fake", 10)

    if request.agent == "scheduler":
        if not any(m.role == "tool" for m in request.messages):
            return reply(tool_calls=[{"id": "call-1", "type": "function", "function": {
                "name": "get_free_slots", "arguments": json.dumps({"from_date": "2027-01-01"})}}])
        offered = json.loads(next(m.content for m in request.messages if m.role == "tool"))
        return reply({"slots": offered[:3], "email_subject": "Interview", "email_body": "Pick one"})
    answers = {
        "job": {"description": "A job.", "rubric": ["Python"]},
        "screening": {"score": 82, "recommendation": "advance", "strengths": ["Python"],
                      "concerns": [], "summary": "Good fit."},
        "interview_kit": {"questions": [{"question": "Tell me about an API", "looks_for": "depth"}]},
        "feedback": {"summary": "Both said hire.", "recommendation": "hire", "risks": []},
        "offer": {"suggested_salary": 75000, "reasoning": "Strong", "letter": "Dear candidate"},
        "comms": {"subject": "Your application", "body": "Thank you"},
        "digest": {"subject": "Digest", "body": "All good"},
    }
    return reply(answers[request.agent])


@activity.defn(name="llm_chat")
async def llm_chat(request: LLMRequest) -> LLMResponse:
    calls["llm_chat"].append(request.agent)
    return _answer(request)


@activity.defn(name="get_job_spec")
async def get_job_spec(job_id: str) -> JobSpec:
    return SPEC


@activity.defn(name="save_job_spec")
async def save_job_spec(spec: JobSpec) -> None:
    calls["save_job_spec"].append(spec)


@activity.defn(name="send_email")
async def send_email(email: Email) -> None:
    calls["send_email"].append(email)


@activity.defn(name="mark_emails_done")
async def mark_emails_done(workflow_id: str, action_type: str) -> None:
    pass


@activity.defn(name="anonymize_cv")
async def anonymize_cv(name: str, cv_text: str) -> str:
    return cv_text.replace(name, "[candidate]")


@activity.defn(name="get_free_slots")
async def get_free_slots(interviewers: list[str], from_date: str, days: int = 5) -> list[str]:
    return SLOTS


@activity.defn(name="book_interview")
async def book_interview(candidate_id: str, interviewer: str, slot: str) -> str:
    calls["book_interview"].append((candidate_id, interviewer, slot))
    if "book_second" in fail and interviewer == SPEC.interviewers[1]:
        fail.discard("book_second")
        raise ApplicationError("taken", type="SlotTaken", non_retryable=True)
    return f"{interviewer}|{slot}"


@activity.defn(name="cancel_booking")
async def cancel_booking(booking_id: str) -> None:
    calls["cancel_booking"].append(booking_id)


@activity.defn(name="run_check")
async def run_check(request: CheckRequest) -> CheckResult:
    return CheckResult(request.kind, True, "ok")


@activity.defn(name="create_work_email")
async def create_work_email(data: OnboardingInput) -> str:
    calls["onboarding"].append("create_work_email")
    return "new.hire@company.test"


@activity.defn(name="delete_work_email")
async def delete_work_email(work_email: str) -> None:
    calls["onboarding"].append("delete_work_email")


@activity.defn(name="create_hr_record")
async def create_hr_record(data: OnboardingInput) -> str:
    calls["onboarding"].append("create_hr_record")
    return data.candidate_id


@activity.defn(name="delete_hr_record")
async def delete_hr_record(candidate_id: str) -> None:
    calls["onboarding"].append("delete_hr_record")


@activity.defn(name="order_laptop")
async def order_laptop(data: OnboardingInput) -> str:
    calls["onboarding"].append("order_laptop")
    if "laptop" in fail:
        raise ApplicationError("No laptops", type="OutOfStock", non_retryable=True)
    return "order-1"


@activity.defn(name="cancel_laptop")
async def cancel_laptop(order_id: str) -> None:
    calls["onboarding"].append("cancel_laptop")


@activity.defn(name="notify_job")
async def notify_job(spec: JobSpec, event: CandidateEvent) -> None:
    calls["notify_job"].append(event)


SERVICES = [
    get_job_spec, save_job_spec, send_email, mark_emails_done, anonymize_cv, get_free_slots,
    book_interview, cancel_booking, run_check, create_work_email, delete_work_email,
    create_hr_record, delete_hr_record, order_laptop, cancel_laptop, notify_job,
]
