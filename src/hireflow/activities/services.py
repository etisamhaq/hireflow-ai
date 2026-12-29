"""Activities that talk to the (simulated) outside world.

Activities are where anything non-deterministic happens: I/O, clocks, randomness. Temporal
retries them on failure, so each one is written to be safe to run more than once (idempotent).
These are plain `def` functions: the worker runs them in a thread pool.
"""

import hashlib
import json
import re
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

from hireflow import db
from hireflow.shared import (
    CheckRequest,
    CheckResult,
    Email,
    JobSpec,
    OnboardingInput,
    ParsedCV,
)

# ---------- jobs ----------


@activity.defn
def save_job_spec(spec: JobSpec) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO jobs (job_id, spec, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT (job_id) DO UPDATE SET spec = excluded.spec",
            (spec.job_id, json.dumps(spec.__dict__), db.now()),
        )


@activity.defn
def get_job_spec(job_id: str) -> JobSpec:
    with db.connect() as conn:
        row = conn.execute("SELECT spec FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if row is None:
        raise ApplicationError(f"Job {job_id} not found", type="JobNotFound", non_retryable=True)
    return JobSpec(**json.loads(row["spec"]))


# ---------- email ----------


@activity.defn
def send_email(email: Email) -> None:
    """Idempotent: the key is unique per activity, so a retry never sends a second copy."""
    info = activity.info()
    key = f"{info.workflow_id}:{info.workflow_run_id}:{info.activity_id}"
    with db.connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO emails (to_addr, subject, body, action, idempotency_key,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (email.to, email.subject, email.body,
             json.dumps(email.action) if email.action else None, key, db.now()),
        )


@activity.defn
def mark_emails_done(workflow_id: str, action_type: str) -> None:
    """Hide the buttons of emails that were already answered."""
    with db.connect() as conn:
        conn.execute(
            "UPDATE emails SET done = 1 WHERE json_extract(action, '$.workflow_id') = ?"
            " AND json_extract(action, '$.type') = ?",
            (workflow_id, action_type),
        )


# ---------- CVs ----------

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_URL = re.compile(r"https?://\S+|www\.\S+|linkedin\.com/\S+|github\.com/\S+", re.I)
_PERSONAL = re.compile(
    r"^(date of birth|dob|age|gender|marital status|nationality|religion)\s*:.*$", re.I | re.M
)


@activity.defn
def anonymize_cv(name: str, cv_text: str) -> str:
    """Remove what screening must not see: name, contacts, links and protected details."""
    text = _EMAIL.sub("[email]", cv_text)
    text = _URL.sub("[link]", text)
    text = _PHONE.sub("[phone]", text)
    text = _PERSONAL.sub("[removed]", text)
    for part in {name, *name.split()}:
        if len(part) > 1:
            text = re.sub(re.escape(part), "[candidate]", text, flags=re.I)
    return text


@activity.defn
def parse_cv_folder(folder: str) -> list[ParsedCV]:
    """Read every CV in a folder. Long running, so it heartbeats its progress: if the worker
    dies, the retry starts from the last file it reported instead of from the beginning."""
    files = sorted(Path(folder).glob("*.txt"))
    parsed: list[ParsedCV] = []
    start = 0
    details = activity.info().heartbeat_details
    if details:
        start, saved = details[0], details[1]
        parsed = [ParsedCV(**p) for p in saved]
        activity.logger.info("Resuming CV import at file %d of %d", start, len(files))
    for index in range(start, len(files)):
        path = files[index]
        text = path.read_text(encoding="utf-8")
        name = text.splitlines()[0].strip() if text.strip() else path.stem
        found = _EMAIL.search(text)
        email = found.group(0) if found else f"{path.stem}@example.com"
        parsed.append(ParsedCV(name=name, email=email.lower(), cv_text=text, file=path.name))
        time.sleep(0.5)  # pretend parsing (or OCR) takes a while
        activity.heartbeat(index + 1, [p.__dict__ for p in parsed])
    return parsed


# ---------- calendar ----------

SLOT_HOURS = (10, 11, 14, 15, 16)


def _busy(interviewer: str, slot: str) -> bool:
    """Each interviewer is busy at about a quarter of the slots (stable, not random)."""
    return hashlib.sha256(f"{interviewer}|{slot}".encode()).digest()[0] % 4 == 0


@activity.defn
def get_free_slots(interviewers: list[str], from_date: str, days: int = 5) -> list[str]:
    """Panel slots where every interviewer is free, over the next working days."""
    start = date.fromisoformat(from_date)
    with db.connect() as conn:
        booked = {(r["interviewer"], r["slot"]) for r in conn.execute("SELECT * FROM bookings")}
    slots: list[str] = []
    day = start
    while len({s[:10] for s in slots}) < days and day < start + timedelta(days=21):
        day += timedelta(days=1)
        if day.weekday() >= 5:
            continue
        for hour in SLOT_HOURS:
            slot = f"{day.isoformat()}T{hour:02d}:00"
            if all(not _busy(i, slot) and (i, slot) not in booked for i in interviewers):
                slots.append(slot)
    return slots


@activity.defn
def book_interview(candidate_id: str, interviewer: str, slot: str) -> str:
    booking_id = f"{candidate_id}:{interviewer}:{slot}"
    with db.connect() as conn:
        existing = conn.execute(
            "SELECT candidate_id FROM bookings WHERE interviewer = ? AND slot = ?",
            (interviewer, slot),
        ).fetchone()
        if existing and existing["candidate_id"] == candidate_id:
            return booking_id  # a retry of a booking that already succeeded
        if existing or db.fault("calendar_conflict"):
            if not existing:
                db.set_fault("calendar_conflict", False)  # the conflict happens once
            raise ApplicationError(
                f"{interviewer} is no longer free at {slot}", type="SlotTaken", non_retryable=True
            )
        conn.execute(
            "INSERT INTO bookings (booking_id, interviewer, slot, candidate_id) VALUES (?,?,?,?)",
            (booking_id, interviewer, slot, candidate_id),
        )
    return booking_id


@activity.defn
def cancel_booking(booking_id: str) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM bookings WHERE booking_id = ?", (booking_id,))


# ---------- checks ----------


@activity.defn
def run_check(request: CheckRequest) -> CheckResult:
    """A slow outside check. Heartbeats so Temporal notices quickly if the worker dies."""
    for _ in range(4):
        time.sleep(0.5)
        activity.heartbeat()
    if request.kind == "background" and db.fault("background_check_fails"):
        return CheckResult(request.kind, False, "A court record needs a manual review.")
    details = {
        "background": "No records found.",
        "references": "Two references confirmed the role, dates and performance.",
        "right_to_work": "Right to work confirmed.",
    }
    return CheckResult(request.kind, True, details.get(request.kind, "Passed."))


# ---------- onboarding (each step has an undo step for the saga) ----------


@activity.defn
def create_work_email(data: OnboardingInput) -> str:
    local = re.sub(r"[^a-z.]", "", data.name.lower().replace(" ", "."))
    work_email = f"{local}@linkedmatrix.example"
    with db.connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO accounts (work_email, candidate_id) VALUES (?, ?)",
            (work_email, data.candidate_id),
        )
    return work_email


@activity.defn
def delete_work_email(work_email: str) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM accounts WHERE work_email = ?", (work_email,))


@activity.defn
def create_hr_record(data: OnboardingInput) -> str:
    with db.connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO hr_records (candidate_id, data) VALUES (?, ?)",
            (data.candidate_id, json.dumps(data.__dict__)),
        )
    return data.candidate_id


@activity.defn
def delete_hr_record(candidate_id: str) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM hr_records WHERE candidate_id = ?", (candidate_id,))


@activity.defn
def order_laptop(data: OnboardingInput) -> str:
    if db.fault("laptop_out_of_stock"):
        raise ApplicationError("No laptops in stock", type="OutOfStock", non_retryable=True)
    order_id = f"order-{uuid.uuid5(uuid.NAMESPACE_URL, data.candidate_id).hex[:8]}"
    with db.connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO laptop_orders (order_id, candidate_id) VALUES (?, ?)",
            (order_id, data.candidate_id),
        )
    return order_id


@activity.defn
def cancel_laptop(order_id: str) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM laptop_orders WHERE order_id = ?", (order_id,))


ALL = [
    save_job_spec, get_job_spec, send_email, mark_emails_done, anonymize_cv, parse_cv_folder,
    get_free_slots, book_interview, cancel_booking, run_check, create_work_email,
    delete_work_email, create_hr_record, delete_hr_record, order_laptop, cancel_laptop,
]
