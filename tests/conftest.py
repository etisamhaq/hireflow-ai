import uuid

import pytest
import pytest_asyncio
from temporalio.api.operatorservice.v1 import AddSearchAttributesRequest
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from hireflow.shared import LLM_TASK_QUEUE, SEARCH_ATTRIBUTES, TASK_QUEUE
from hireflow.worker import WORKFLOWS
from tests import fakes


@pytest_asyncio.fixture(scope="session")
async def env():
    # The time-skipping test server: when every workflow is only waiting on timers, it jumps
    # straight to the next timer. A 7-day offer expiry takes milliseconds.
    async with await WorkflowEnvironment.start_time_skipping() as env:
        # Register our custom search attributes, as the dev server script does.
        await env.client.operator_service.add_search_attributes(AddSearchAttributesRequest(
            namespace=env.client.namespace,
            search_attributes={key.name: key.indexed_value_type for key in SEARCH_ATTRIBUTES},
        ))
        yield env


@pytest_asyncio.fixture(scope="session")
async def local_env():
    # The real dev server, for features the time-skipping server lacks (search attributes,
    # Continue-As-New suggestions). Downloads the Temporal CLI the first time.
    async with await WorkflowEnvironment.start_local(search_attributes=SEARCH_ATTRIBUTES) as env:
        yield env


@pytest.fixture(autouse=True)
def reset_fakes():
    fakes.reset()


def workers(client, task_queue: str | None = None):
    queue = task_queue or TASK_QUEUE
    return [
        Worker(client, task_queue=queue, workflows=WORKFLOWS, activities=fakes.SERVICES),
        Worker(client, task_queue=LLM_TASK_QUEUE, activities=[fakes.llm_chat]),
    ]


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"
