# Demo script (about 15 minutes)

Start the four commands from the README, then open the web app (http://localhost:8000) and the Temporal UI (http://localhost:8233) side by side.

1. **Job agent.** Jobs → **New job** → Create. A `job-...` workflow appears in the Temporal UI, its `llm_chat` activity writes the description, and the rubric shows in the app.
2. **Parallel screening and heartbeats.** Click **Import sample CVs**. Open the `import-...` workflow: one `parse_cv_folder` activity (heartbeating), then six `submit_application` activities, each starting a `cand-...` workflow. Cards appear with AI scores. Open Maria Garcia: the screening never saw her date of birth or nationality.
3. **Duplicate.** Apply → pick Amina's sample CV → Submit. "Already applied" (Update-With-Start).
4. **Update with validator.** Inbox → `rita@...` → approve Amina. Then, in the Temporal UI, try `temporal workflow update execute --name hiring_decision ...` at the wrong stage, or send a review as a stranger through the API: the validator rejects it.
5. **Agent with a tool.** Amina's workflow history shows `llm_chat` → `get_free_slots` → `llm_chat`. Inbox → Amina → pick a time.
6. **Saga.** Before picking the time, turn on **calendar_conflict** in Ops. The first booking is cancelled, and new times are emailed.
7. **Child workflows.** After booking, two `cand-...-interview-N` children run in parallel. Inbox → `ana@...` and `bilal@...` → submit feedback.
8. **Timers.** Leave Daniel waiting for review. With 60-second days, a reminder comes after 2 minutes and an escalation to `hamid@...` after 5.
9. **Nexus.** Hamid approves the hire. Switch the Temporal UI to the `checks` namespace to see the background check workflow.
10. **Counter-offer.** Hamid approves an offer (try a salary above the band first: refused). Amina counters at 88000. The offer agent suggests a number, and Hamid approves again.
11. **Saga again.** Turn on **laptop_out_of_stock**, then Amina accepts. Onboarding undoes the HR record and the work email, and Rita gets an email.
12. **Durability.** Stop the worker (Ctrl+C) while something is waiting, apply a new candidate, then start the worker again. Everything continues.
13. **Cancellation.** Open a candidate → **Withdraw**. The clean-up email is sent. Or click **Close job**: everyone not interviewed yet is cancelled by the job entity.
14. **Schedules and audit.** Ops → **Run now** on the digest. Rita gets an AI summary. The audit trail shows every agent call, its provider and its tokens.
15. **Encryption.** In the Temporal UI, payloads are ciphertext. Set the Data Encoder to `http://localhost:8000/codec` and they become readable.
