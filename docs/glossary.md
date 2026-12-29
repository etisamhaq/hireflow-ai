# Glossary

Every technical word used in these docs, in one line each. They're in alphabetical order.

| Word | Meaning |
|---|---|
| **Activity** | One step that touches the outside world (email, AI call, database); it can fail and is retried. |
| **Agent** | An AI model that answers, or uses tools, to do one job, such as scoring a CV. |
| **Agent loop** | Ask the AI, run the tools it asks for, give it the results, and repeat until it answers. |
| **AES-GCM** | A standard, strong way to encrypt data with a secret key. |
| **Audit trail** | A record of every step: what ran, when, how long, and whether it worked. |
| **Backoff** | Waiting longer after each failed try: 2 s, then 4 s, 8 s and so on. |
| **Cancel** | Ask a workflow to stop, and let it clean up first. |
| **Catch-up window** | How late a missed schedule can still run after the server comes back. |
| **Child workflow** | A workflow started by another workflow, to do one part of the job. |
| **Codec** | Code that changes data on the way in and out of Temporal; here, it encrypts it. |
| **Codec server** | A small web endpoint that lets the Temporal UI decrypt data in your browser. |
| **Compensation** | The undo step for something already done, such as deleting an account that was created. |
| **Continue-As-New** | End a long workflow and start it again fresh, with the same ID and its state carried over. |
| **CORS** | A browser rule saying which websites may call an API; we allow the Temporal UI. |
| **Determinism** | Same history in, same decisions out, every time the workflow code is replayed. |
| **Dev server** | A small Temporal server for your own laptop, with its UI included. |
| **Durable** | Survives crashes and restarts, because every step is saved. |
| **Endpoint (Nexus)** | A named address that routes calls to another team's namespace and task queue. |
| **Entity workflow** | A long-lived workflow that represents one thing (here, a job) and receives events about it. |
| **Escalation** | When nobody answers in time, ask someone more senior. |
| **Event history** | The saved list of everything that happened in a workflow. |
| **Fallback** | A second option when the first fails, such as Cloudflare when Groq is down. |
| **Fault (simulated)** | A switch in the Ops page that makes a fake system fail, to show recovery. |
| **Handler** | The function that runs when a Signal, Query or Update arrives. |
| **Heartbeat** | A long activity saying "I'm still alive, and here's my progress". |
| **Heartbeat timeout** | If no heartbeat comes within this time, the activity is treated as dead and retried. |
| **Idempotent** | Doing it twice has the same effect as doing it once, such as never sending the same email twice. |
| **Interceptor** | Code that wraps every activity or workflow call, for logging, auditing or tracing. |
| **JSON mode** | Asking the AI to reply only with valid JSON data. |
| **Namespace** | A separate space in Temporal, like a folder; here `default` and `checks`. |
| **Nexus** | A way to call another team's workflows through a contract, across namespaces. |
| **Non-retryable error** | An error that won't fix itself by trying again, so the workflow handles it instead. |
| **Nonce** | A random number used once per encryption, so the same data never encrypts the same way twice. |
| **Operation (Nexus)** | One function in a Nexus service, such as `run_check`. |
| **Overlap policy** | What a schedule does if the last run is still going; here, skip the new one. |
| **Parallel** | Several things running at the same time instead of one after another. |
| **Patch** | An `if` in workflow code that lets old running workflows keep the old logic after a code change. |
| **Payload** | Any data sent to or from Temporal: inputs, results, signals. |
| **Query** | Read a workflow's current state without changing it. |
| **Rate limit** | A provider's limit on how many requests you may send; going over gives HTTP 429. |
| **Replay** | Rebuilding a workflow's state by running its code against its saved history. |
| **Replay test** | A test that replays real histories against new code, to catch changes that would break running workflows. |
| **Reset** | Rewind a workflow to an earlier step and run it again from there. |
| **Retry policy** | The rules for trying again: how often, how long to wait, and when to give up. |
| **Run ID** | The ID of one run of a workflow; Continue-As-New makes a new run with the same workflow ID. |
| **Rubric** | The list of things a CV is scored against, written by the job agent. |
| **Saga** | A series of steps where, if one fails, the earlier ones are undone in reverse order. |
| **Sandbox** | Temporal's protection that stops workflow code from doing things that break determinism. |
| **Schedule** | Temporal's version of cron: start a workflow every hour, every day and so on. |
| **Search attribute** | A field on a workflow you can search and filter by, such as `HireflowStage`. |
| **Signal** | Send a message to a running workflow, without waiting for an answer. |
| **Signal-With-Start** | Send a Signal, and start the workflow first if it isn't running, in one call. |
| **Static summary** | A short label on a workflow or activity, shown in the Temporal UI. |
| **Task queue** | A named line of work that workers pick tasks from. |
| **Terminate** | Kill a workflow at once, with no clean-up. |
| **Time-skipping** | A test server that jumps over waiting time, so 3 days pass in milliseconds. |
| **Timeout** | The longest something may take before it's treated as failed. |
| **Timer** | A wait stored on the Temporal server, which survives restarts. |
| **Tool (agent)** | A function the AI may ask to run, such as `get_free_slots`. |
| **Update** | Send a request to a running workflow and wait for its answer or error. |
| **Update-With-Start** | Send an Update, and start the workflow first if it isn't running, in one call. |
| **Validator** | A check that runs before an Update is accepted, and refuses bad requests. |
| **Visibility** | Temporal's ability to list and search workflows. |
| **Worker** | A program that picks tasks from task queues and runs your workflow and activity code. |
| **Worker Versioning** | Running old and new worker code side by side, with each workflow kept on the right one. |
| **Workflow** | The whole process written as code, saved step by step so it survives crashes. |
| **Workflow ID** | The unique name of a workflow, such as `cand-<job>-<hash>`. |
