# Waiting for people: durable timers

Hiring is mostly waiting: for the recruiter, the candidate, interviewers and the hiring manager. In a normal program, waiting 3 days means a process and its memory held for 3 days. In Temporal, the **timer lives in the server**. The worker can restart, be redeployed, or be off for the whole wait.

`workflows/common.py`:

```python
async def wait_with_reminder(ready, reminder_after, timeout, remind) -> bool:
    try:
        await workflow.wait_condition(ready, timeout=timedelta(seconds=reminder_after))
        return True
    except asyncio.TimeoutError:
        await remind()            # e.g. "Reminder: please choose an interview time"
    try:
        await workflow.wait_condition(ready, timeout=...)
        return True
    except asyncio.TimeoutError:
        return False              # gave up
```

`wait_condition` wakes up when a Signal or Update makes `ready()` true, or when the timer fires, whichever comes first.

| Wait | Reminder | Gives up after | Then |
|---|---|---|---|
| Recruiter's screening review | 2 days | 5 days | Escalates to the hiring manager and keeps waiting |
| Candidate picks a time | 2 days | 3 days | Closes as "no response" and emails the recruiter |
| Interviewer feedback | 1 day | 3 days | Continues without that feedback |
| Candidate answers the offer | 5 days | 7 days | The offer expires |
| Hiring decision, offer approval | none | never | Waits as long as it takes; the SLA schedule nags instead |

The days come from `Timing.from_days_scale(HIREFLOW_SECONDS_PER_DAY)`. The demo default is 60 seconds per day.

## Try it

Apply as a candidate and never pick a time. With 60-second days, you get the reminder after 2 minutes, and the application closes after 3. In the tests, the same 3 days pass in milliseconds ([testing](18-testing.md)).
