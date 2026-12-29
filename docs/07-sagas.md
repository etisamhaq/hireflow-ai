# Undoing work: sagas

There's no transaction across an email system, an HR system and a laptop supplier. A **saga** does each step, remembers how to undo it, and if a later step fails, runs the undo steps in reverse order. Temporal makes the saga reliable: the list of undo steps is workflow state, so even a crash in the middle of undoing continues correctly.

## Onboarding (`workflows/onboarding.py`)

```text
create_work_email   → undo: delete_work_email
create_hr_record    → undo: delete_hr_record
order_laptop        → fails (OutOfStock)
                    → run: delete_hr_record, then delete_work_email
```

The result says what was undone. The candidate workflow emails the recruiter and ends as `onboarding_failed`.

## Booking the interview panel (`_book_panel` in `workflows/candidate.py`)

Each interviewer is booked one by one. If one booking fails (`SlotTaken`), the bookings already made are cancelled, the candidate is told, and the scheduler agent proposes new times. The bookings are made one by one, not in parallel, so there's never a booking that has to be undone while it's still being made.

## Try it

In **Ops**:

- Turn on **laptop_out_of_stock** and take a candidate to "accept offer". In the Temporal UI, open `cand-...-onboarding` and see the undo activities.
- Turn on **calendar_conflict** and pick an interview time. The second interviewer's booking fails, the first is cancelled, and new times are emailed.
