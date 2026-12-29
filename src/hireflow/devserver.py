"""Start a local Temporal dev server for HireFlow: `uv run hireflow-dev-server`.

The Python SDK downloads the Temporal CLI the first time. The server keeps its data in
.temporal/dev.db, so workflows survive a restart of the server too. It also:
- creates the `checks` namespace for the background-check team,
- registers HireFlow's custom search attributes,
- creates the Nexus endpoint that connects the two namespaces.
"""

import asyncio
import logging

from temporalio.api.nexus.v1 import EndpointSpec, EndpointTarget
from temporalio.api.operatorservice.v1 import CreateNexusEndpointRequest
from temporalio.service import RPCError, RPCStatusCode
from temporalio.testing import WorkflowEnvironment

from hireflow.config import ROOT
from hireflow.shared import CHECKS_NAMESPACE, CHECKS_TASK_QUEUE, NEXUS_ENDPOINT, SEARCH_ATTRIBUTES


async def create_nexus_endpoint(env: WorkflowEnvironment) -> None:
    request = CreateNexusEndpointRequest(spec=EndpointSpec(
        name=NEXUS_ENDPOINT,
        target=EndpointTarget(worker=EndpointTarget.Worker(
            namespace=CHECKS_NAMESPACE, task_queue=CHECKS_TASK_QUEUE)),
    ))
    try:
        await env.client.operator_service.create_nexus_endpoint(request)
        logging.info("Created Nexus endpoint %s -> %s/%s", NEXUS_ENDPOINT, CHECKS_NAMESPACE,
                     CHECKS_TASK_QUEUE)
    except RPCError as exc:
        if exc.status != RPCStatusCode.ALREADY_EXISTS:
            raise
        logging.info("Nexus endpoint %s already exists", NEXUS_ENDPOINT)


async def run() -> None:
    folder = ROOT / ".temporal"
    folder.mkdir(exist_ok=True)
    env = await WorkflowEnvironment.start_local(
        port=7233,
        ui=True,
        ui_port=8233,
        search_attributes=SEARCH_ATTRIBUTES,
        dev_server_database_filename=str(folder / "dev.db"),
        dev_server_extra_args=["--namespace", CHECKS_NAMESPACE],
        dev_server_log_level="warn",
    )
    async with env:
        await create_nexus_endpoint(env)
        logging.info("Temporal is running: gRPC localhost:7233, UI http://localhost:8233")
        logging.info("Press Ctrl+C to stop.")
        await asyncio.Event().wait()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
