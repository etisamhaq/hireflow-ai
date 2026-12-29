# Calling another team: Nexus

Background checks belong to another team, which has its own namespace (`checks`), its own workers and its own release cycle. HireFlow shouldn't start their workflows directly or know their task queues. **Nexus** gives them a contract.

## The pieces (`workflows/checks.py`)

1. **Service definition** (the contract both teams share):
   ```python
   @nexusrpc.service
   class BackgroundCheckService:
       run_check: nexusrpc.Operation[CheckRequest, CheckResult]
   ```
2. **Handler**, run by the checks team's worker. An asynchronous operation starts their workflow:
   ```python
   @nexus.workflow_run_operation
   async def run_check(self, ctx, request):
       return await ctx.start_workflow(BackgroundCheckWorkflow.run, request, id=..., task_queue=...)
   ```
3. **Endpoint** `hireflow-checks`, which routes to namespace `checks`, task queue `hireflow-checks`. `hireflow-dev-server` creates it, like `temporal operator nexus endpoint create`.
4. **Caller**, in `CandidateWorkflow._background_check`:
   ```python
   client = workflow.create_nexus_client(service=BackgroundCheckService, endpoint=NEXUS_ENDPOINT)
   return await client.execute_operation(BackgroundCheckService.run_check, request,
                                         schedule_to_close_timeout=timedelta(minutes=10))
   ```

The caller's history shows one Nexus operation. The checks team's namespace has its own full workflow history. Retries, timeouts and cancellation work across the boundary.

## Try it

Take a candidate past the hiring decision. In the Temporal UI, switch the namespace to `checks` and open `check-...-background`. Turn on **background_check_fails** in Ops to see a failed check reach the offer approval email.

Set `HIREFLOW_USE_NEXUS=false` to run the same check as a plain activity instead.
