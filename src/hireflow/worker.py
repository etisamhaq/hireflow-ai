"""Run every HireFlow worker in one process: `uv run hireflow-worker`.

Three workers, to show how task queues split work:
- `hireflow`: all workflows and the simulated services (sync activities, in a thread pool)
- `hireflow-llm`: only LLM calls, with a low concurrency limit to respect provider rate limits
- `hireflow-checks` in the `checks` namespace: the background-check team's workflow and its
  Nexus service handler
"""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

from temporalio.worker import Worker

from hireflow.activities import ai, services, temporal_ops
from hireflow.client import connect
from hireflow.config import get_settings
from hireflow.interceptors import AuditInterceptor
from hireflow.workflows.bulk import BulkImportWorkflow
from hireflow.workflows.candidate import CandidateWorkflow
from hireflow.workflows.checks import BackgroundCheckHandler, BackgroundCheckWorkflow
from hireflow.workflows.interview import InterviewWorkflow
from hireflow.workflows.job import JobWorkflow
from hireflow.workflows.onboarding import OnboardingWorkflow
from hireflow.workflows.scheduled import PipelineDigestWorkflow, SlaWatchWorkflow

WORKFLOWS = [
    CandidateWorkflow, JobWorkflow, InterviewWorkflow, OnboardingWorkflow, BulkImportWorkflow,
    PipelineDigestWorkflow, SlaWatchWorkflow,
]


async def run() -> None:
    s = get_settings()
    client = await connect()
    checks_client = await connect(s.checks_namespace)
    interceptors = [AuditInterceptor()]
    with ThreadPoolExecutor(max_workers=20) as pool:
        workers = [
            Worker(
                client, task_queue=s.task_queue, workflows=WORKFLOWS,
                activities=[*services.ALL, *temporal_ops.ALL], activity_executor=pool,
                interceptors=interceptors,
            ),
            Worker(
                client, task_queue=s.llm_task_queue, activities=ai.ALL,
                max_concurrent_activities=4, interceptors=interceptors,
            ),
            Worker(
                checks_client, task_queue=s.checks_task_queue,
                workflows=[BackgroundCheckWorkflow], activities=[services.run_check],
                nexus_service_handlers=[BackgroundCheckHandler()], activity_executor=pool,
                interceptors=interceptors,
            ),
        ]
        logging.info("HireFlow workers running on %s", s.temporal_address)
        await asyncio.gather(*(w.run() for w in workers))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
