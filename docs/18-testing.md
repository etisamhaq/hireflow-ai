# Testing

```bash
uv run pytest
```

## Fake activities

Workflows only know activities **by name**. `tests/fakes.py` defines fakes with the same names (`@activity.defn(name="llm_chat")` and so on), and `tests/conftest.py` starts test workers with them. The fakes give fixed answers (the scheduler fake even makes a tool call), record every call in `fakes.calls`, and can be told to fail (`fakes.fail.add("laptop")`). The tests make no network calls and use no API keys.

## Time-skipping

`WorkflowEnvironment.start_time_skipping()` starts a test server that **jumps time forward** when all workflows are only waiting on timers. In `test_no_reply_closes_after_three_days`, the workflow waits 2 days, sends a reminder, waits 1 more day and closes. The test finishes in under a second.

## What's covered

| Test | Shows |
|---|---|
| `test_happy_path_hires_the_candidate` | Updates, Signals, child workflows, the agent loop with a tool, onboarding |
| `test_validators_reject_bad_updates` | Validators, and that a rejected Update changes nothing |
| `test_no_reply_closes_after_three_days` | Durable timers, the reminder, time-skipping |
| `test_failed_booking_cancels_the_others` | The booking saga |
| `test_cancel_runs_clean_up` | Cancellation and clean-up activities |
| `test_replay_is_deterministic` | Replaying a real history against the current code |
| `test_onboarding_saga_undoes_in_reverse` | Saga compensation order |
| `test_job_continues_as_new_and_keeps_its_state` | Continue-As-New, on the real dev server |
| `test_codec_round_trip_and_ciphertext` | Encryption |

## Replay tests in real life

Download histories from production (`temporal workflow show --output json`, or `handle.fetch_history()`), save them in the repo, and replay them in CI with `Replayer`. A pull request that breaks running workflows then fails before it's merged.
