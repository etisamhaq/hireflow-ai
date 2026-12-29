"""Create (or update) HireFlow's Temporal Schedules: `uv run hireflow-schedules`.

Schedules replace cron jobs: Temporal starts the workflow on time, remembers missed runs (catch-
up window), never starts two at once (overlap policy), and can be paused, triggered or back-
filled from the UI or CLI.
"""

import asyncio
import logging
from datetime import timedelta

from temporalio.client import (
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleIntervalSpec,
    SchedulePolicy,
    ScheduleSpec,
    ScheduleUpdate,
    ScheduleUpdateInput,
)
from temporalio.client import ScheduleOverlapPolicy

from hireflow.client import connect
from hireflow.config import get_settings


def schedules() -> dict[str, Schedule]:
    s = get_settings()
    day = timedelta(seconds=s.seconds_per_day)
    policy = SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=day)
    return {
        "hireflow-daily-digest": Schedule(
            action=ScheduleActionStartWorkflow("PipelineDigestWorkflow", id="hireflow-digest",
                                               task_queue=s.task_queue),
            spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=day)]),
            policy=policy,
        ),
        "hireflow-sla-watch": Schedule(
            action=ScheduleActionStartWorkflow("SlaWatchWorkflow", 3.0, id="hireflow-sla",
                                               task_queue=s.task_queue),
            spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=day / 4)]),
            policy=policy,
        ),
    }


async def run() -> None:
    client = await connect()
    for schedule_id, schedule in schedules().items():
        try:
            await client.create_schedule(schedule_id, schedule)
            logging.info("Created schedule %s", schedule_id)
        except ScheduleAlreadyRunningError:
            async def replace(_: ScheduleUpdateInput, new: Schedule = schedule) -> ScheduleUpdate:
                return ScheduleUpdate(schedule=new)

            await client.get_schedule_handle(schedule_id).update(replace)
            logging.info("Updated schedule %s", schedule_id)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    asyncio.run(run())
