# Exercises

Each one changes HireFlow to practise one concept. They're roughly in order of difficulty.

1. **New Signal.** Let a candidate add a note at any time ("I'm also interviewing elsewhere"). Store it, show it in `status()`, and include it in the feedback agent's input.
2. **New timer.** If the hiring manager doesn't decide within 4 days, send them a reminder, and after 6 days escalate to the recruiter. Reuse `wait_with_reminder` and test it with time-skipping.
3. **Patch a change.** Make the screening agent see the job description too, but only for new workflows (`workflow.patched`). Prove it with a replay test of a history recorded before the change.
4. **Parallel agents.** Ask two different screening agents (Groq and Cloudflare models) in parallel and average their scores. Show the disagreement to the recruiter.
5. **Update with a new validator.** Add `reopen_screening`: the hiring manager can move a rejected candidate back to review within 7 days, and the validator enforces the 7 days with `workflow.now()`.
6. **Saga step.** Add "create a Slack account" to onboarding, with its undo step, and a fault switch to make it fail.
7. **Schedule.** Add a weekly schedule that closes candidates stuck in `awaiting_slot` for more than 10 days (visibility query, then cancel).
8. **Worker Versioning.** Run two worker versions with `WorkerDeploymentConfig`, pin running candidates to v1, and send new ones to v2.
9. **OpenTelemetry.** Add `temporalio.contrib.opentelemetry.TracingInterceptor` and send traces to Jaeger.
10. **OpenAI Agents SDK.** Rebuild the scheduler agent with Temporal's OpenAI Agents SDK integration (`OpenAIAgentsPlugin`, `activity_as_tool`), using an OpenAI-compatible model. Compare its history with the hand-written loop.
11. **Nexus sync operation.** Add a synchronous Nexus operation `estimate_check_days(kind) -> int` to the checks service, and show its estimate in the offer approval email.
12. **Key rotation.** Add a second encryption key. Encode with the new key, decode with both, and prove old workflows still work.
