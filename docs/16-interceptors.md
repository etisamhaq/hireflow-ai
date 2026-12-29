# Audit trail: interceptors

An **interceptor** wraps every call of one kind (here, every activity execution) without changing the code it wraps. It's the place for cross-cutting work: logging, tracing, metrics, auth headers.

`src/hireflow/interceptors.py`:

```python
class _AuditActivity(ActivityInboundInterceptor):
    async def execute_activity(self, input):
        # time it, run it, and for LLM calls record agent, provider, model and tokens
        ...
        await asyncio.to_thread(db.audit, info.activity_type, info.workflow_id, info.attempt, ...)
```

It's added to every worker in `worker.py` (`interceptors=[AuditInterceptor()]`).

Each row records:
- the time, activity name, workflow ID, attempt number and duration,
- `ok`, or the error,
- for `llm_chat`, which agent, which provider and model, and how many tokens.

The **Ops** page shows the latest 100 rows. It's the easiest way to see:
- retries (attempt 2, 3 and so on),
- the Groq to Cloudflare fallback,
- how many tokens each agent uses,
- that every AI-supported hiring step can be audited.

Other interceptor ideas are in [exercises](exercises.md): OpenTelemetry tracing (`temporalio.contrib.opentelemetry`), and a workflow interceptor that logs every Update with who sent it.
