"""Types shared by workflows, activities and the API.

Everything here is a plain dataclass, so Temporal's default data converter can store it in the
event history. Keep these files free of I/O: workflow code imports them inside the sandbox.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from temporalio.common import SearchAttributeKey

# Task queues. Constants (not settings) because workflow code must not read the environment.
TASK_QUEUE = "hireflow"  # workflows and the simulated services
LLM_TASK_QUEUE = "hireflow-llm"  # LLM calls only, so their concurrency can be limited
CHECKS_TASK_QUEUE = "hireflow-checks"  # the background-check service, in its own namespace
CHECKS_NAMESPACE = "checks"
NEXUS_ENDPOINT = "hireflow-checks"

# Custom search attributes, registered on the dev server by `hireflow-dev-server`.
# They let the Temporal UI and our API filter candidates: JobId = "job-1" AND Stage = "offer_sent".
SA_JOB_ID = SearchAttributeKey.for_keyword("HireflowJobId")
SA_STAGE = SearchAttributeKey.for_keyword("HireflowStage")
SA_SCORE = SearchAttributeKey.for_float("HireflowScore")
SEARCH_ATTRIBUTES = [SA_JOB_ID, SA_STAGE, SA_SCORE]


class Stage(StrEnum):
    APPLIED = "applied"
    SCREENING = "screening"
    AWAITING_SCREENING_REVIEW = "awaiting_screening_review"
    SCHEDULING = "scheduling"
    AWAITING_SLOT = "awaiting_slot"
    INTERVIEWS = "interviews"
    AWAITING_DECISION = "awaiting_decision"
    CHECKS = "checks"
    AWAITING_OFFER_APPROVAL = "awaiting_offer_approval"
    OFFER_SENT = "offer_sent"
    ONBOARDING = "onboarding"
    HIRED = "hired"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    NO_RESPONSE = "no_response"
    OFFER_DECLINED = "offer_declined"
    ONBOARDING_FAILED = "onboarding_failed"


FINAL_STAGES = {
    Stage.HIRED,
    Stage.REJECTED,
    Stage.WITHDRAWN,
    Stage.NO_RESPONSE,
    Stage.OFFER_DECLINED,
    Stage.ONBOARDING_FAILED,
}
# Stages a job closing will cancel: the candidate has not been interviewed yet.
EARLY_STAGES = {
    Stage.APPLIED,
    Stage.SCREENING,
    Stage.AWAITING_SCREENING_REVIEW,
    Stage.SCHEDULING,
    Stage.AWAITING_SLOT,
}


@dataclass
class Timing:
    """Waiting times in seconds. Computed once by the caller and passed in, so the workflow
    stays deterministic (it never reads settings or the clock to decide how long to wait)."""

    review_reminder: float
    review_timeout: float
    reply_reminder: float
    reply_timeout: float
    feedback_reminder: float
    feedback_timeout: float
    offer_reminder: float
    offer_expiry: float

    @classmethod
    def from_days_scale(cls, seconds_per_day: float) -> "Timing":
        day = seconds_per_day
        return cls(
            review_reminder=2 * day,
            review_timeout=5 * day,
            reply_reminder=2 * day,
            reply_timeout=3 * day,
            feedback_reminder=1 * day,
            feedback_timeout=3 * day,
            offer_reminder=5 * day,
            offer_expiry=7 * day,
        )


# ---------- jobs ----------


@dataclass
class JobSpec:
    job_id: str
    title: str
    notes: str
    salary_min: int
    salary_max: int
    currency: str
    recruiter: str
    hiring_manager: str
    interviewers: list[str]
    description: str = ""
    rubric: list[str] = field(default_factory=list)


@dataclass
class CandidateSummary:
    candidate_id: str
    name: str
    stage: str
    score: float | None = None


@dataclass
class JobState:
    """What JobWorkflow carries over Continue-As-New."""

    spec: JobSpec
    open: bool = True
    candidates: dict[str, CandidateSummary] = field(default_factory=dict)
    generation: int = 0


@dataclass
class CandidateEvent:
    candidate_id: str
    name: str
    stage: str
    score: float | None = None


# ---------- candidates ----------


@dataclass
class Application:
    job_id: str
    candidate_id: str
    name: str
    email: str
    cv_text: str


@dataclass
class CandidateInput:
    application: Application
    timing: Timing
    use_nexus: bool = True


@dataclass
class ApplicationReceipt:
    candidate_id: str
    duplicate: bool
    stage: str


@dataclass
class ScreeningResult:
    score: float
    recommendation: str  # "advance" | "hold" | "reject"
    strengths: list[str]
    concerns: list[str]
    summary: str


@dataclass
class Review:
    """A person's decision on a stage, sent as a Workflow Update."""

    approve: bool
    by: str
    note: str = ""


@dataclass
class SlotReply:
    """The candidate's reply to the interview invitation, sent as a Signal."""

    slot: str = ""
    reschedule: bool = False
    message: str = ""


@dataclass
class Feedback:
    interviewer: str
    rating: int  # 1 to 5
    recommendation: str  # "hire" | "no_hire"
    notes: str


@dataclass
class InterviewInput:
    candidate_id: str
    candidate_name: str
    job_title: str
    interviewer: str
    slot: str
    cv_text: str
    rubric: list[str]
    timing: Timing


@dataclass
class OfferApproval:
    salary: int
    start_date: str
    by: str
    approve: bool = True
    note: str = ""


@dataclass
class OfferReply:
    """The candidate's answer to the offer, sent as a Signal."""

    decision: str  # "accept" | "decline" | "counter"
    counter_salary: int | None = None
    message: str = ""


@dataclass
class CheckRequest:
    candidate_id: str
    name: str
    kind: str  # "background" | "references" | "right_to_work"


@dataclass
class CheckResult:
    kind: str
    passed: bool
    details: str


@dataclass
class OnboardingInput:
    candidate_id: str
    name: str
    personal_email: str
    job_title: str
    start_date: str
    manager: str


@dataclass
class OnboardingResult:
    completed: bool
    work_email: str = ""
    error: str = ""
    compensated: list[str] = field(default_factory=list)


@dataclass
class HistoryEntry:
    at: str
    text: str


@dataclass
class CandidateStatus:
    candidate_id: str
    job_id: str
    name: str
    email: str
    stage: str
    waiting_for: str
    screening: ScreeningResult | None
    slot: str
    proposed_slots: list[str]
    feedback: list[Feedback]
    feedback_summary: str
    checks: list[CheckResult]
    offer_salary: int | None
    offer_start_date: str
    history: list[HistoryEntry]


# ---------- email (simulated) ----------


@dataclass
class Email:
    to: str
    subject: str
    body: str
    # Buttons the simulated inbox shows, e.g. {"type": "choose_slot", "workflow_id": ..., ...}
    action: dict | None = None


# ---------- LLM ----------


@dataclass
class LLMMessage:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str = ""
    tool_calls: list[dict] | None = None
    tool_call_id: str | None = None
    name: str | None = None


@dataclass
class LLMRequest:
    agent: str
    messages: list[LLMMessage]
    tools: list[dict] | None = None
    json_mode: bool = False
    fast: bool = False
    max_tokens: int = 1500


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[dict]
    provider: str
    model: str
    tokens: int


# ---------- bulk import ----------


@dataclass
class BulkImportInput:
    job_id: str
    folder: str
    timing: Timing
    use_nexus: bool = True


@dataclass
class ParsedCV:
    name: str
    email: str
    cv_text: str
    file: str


@dataclass
class BulkImportResult:
    imported: int
    duplicates: int
    files: list[str]
