"""The background-check service: a separate team's workflow, in its own namespace.

HireFlow calls it through a Nexus endpoint instead of starting the workflow directly. Nexus gives
the two teams a contract (the service definition below) and lets each one deploy, scale and
secure its own namespace. The caller sees one durable operation, even though a whole workflow
runs on the other side.
"""

from datetime import timedelta

import nexusrpc
from temporalio import nexus, workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services
    from hireflow.shared import CHECKS_TASK_QUEUE, CheckRequest, CheckResult


@nexusrpc.service
class BackgroundCheckService:
    """The contract both sides share."""

    run_check: nexusrpc.Operation[CheckRequest, CheckResult]


@workflow.defn
class BackgroundCheckWorkflow:
    @workflow.run
    async def run(self, request: CheckRequest) -> CheckResult:
        # A real provider takes days; a short durable timer stands in for that wait.
        await workflow.sleep(timedelta(seconds=5))
        return await workflow.execute_activity(
            services.run_check,
            request,
            start_to_close_timeout=timedelta(seconds=60),
            heartbeat_timeout=timedelta(seconds=5),
            retry_policy=RetryPolicy(maximum_attempts=5),
        )


@nexusrpc.handler.service_handler(service=BackgroundCheckService)
class BackgroundCheckHandler:
    @nexus.workflow_run_operation
    async def run_check(
        self, ctx: nexus.WorkflowRunOperationContext, request: CheckRequest
    ) -> nexus.WorkflowHandle[CheckResult]:
        # An asynchronous operation: start a workflow and let Nexus wait for its result.
        return await ctx.start_workflow(
            BackgroundCheckWorkflow.run,
            request,
            id=f"check-{request.candidate_id}-{request.kind}",
            task_queue=CHECKS_TASK_QUEUE,
        )
