"""Onboarding saga, job entity (Continue-As-New), codec and agent helpers."""

import asyncio
import base64
import dataclasses
import os
from contextlib import AsyncExitStack

from temporalio.api.common.v1 import Payload

from hireflow.agents.runtime import parse_json
from hireflow.codec import EncryptionCodec
from hireflow.shared import (
    TASK_QUEUE,
    CandidateEvent,
    JobState,
    OnboardingInput,
)
from hireflow.workflows.job import EVENTS_PER_RUN, JobWorkflow
from hireflow.workflows.onboarding import OnboardingWorkflow
from tests import fakes
from tests.conftest import unique, workers

ONBOARDING = OnboardingInput("cand-1", "Sara Khan", "sara@x.test", "Engineer", "2099-01-01", "hamid@x.test")


async def test_onboarding_saga_undoes_in_reverse(env):
    fakes.fail.add("laptop")
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        result = await env.client.execute_workflow(
            OnboardingWorkflow.run, ONBOARDING, id=unique("onb"), task_queue=TASK_QUEUE)
    assert not result.completed
    assert result.compensated == ["HR record", "work email"]
    assert fakes.calls["onboarding"] == [
        "create_work_email", "create_hr_record", "order_laptop", "delete_hr_record",
        "delete_work_email",
    ]


async def test_onboarding_succeeds(env):
    async with AsyncExitStack() as stack:
        for w in workers(env.client):
            await stack.enter_async_context(w)
        result = await env.client.execute_workflow(
            OnboardingWorkflow.run, ONBOARDING, id=unique("onb"), task_queue=TASK_QUEUE)
    assert result.completed and result.work_email == "new.hire@company.test"


async def test_job_continues_as_new_and_keeps_its_state(local_env):
    queue = unique("q")
    async with AsyncExitStack() as stack:
        for w in workers(local_env.client, queue):
            await stack.enter_async_context(w)
        spec = dataclasses.replace(fakes.SPEC, job_id=unique("job"))
        handle = await local_env.client.start_workflow(
            JobWorkflow.run, JobState(spec=spec), id=f"job-{spec.job_id}", task_queue=queue)
        first_run = (await handle.describe()).run_id
        for n in range(EVENTS_PER_RUN + 5):
            await handle.signal(JobWorkflow.candidate_event,
                                CandidateEvent(f"c{n}", f"Person {n}", "screening", 50.0))
        for _ in range(100):
            state = await handle.query(JobWorkflow.summary)
            if state.generation >= 1 and len(state.candidates) == EVENTS_PER_RUN + 5:
                break
            await asyncio.sleep(0.1)
        assert state.generation >= 1
        assert len(state.candidates) == EVENTS_PER_RUN + 5  # nothing lost across the new run
        assert (await handle.describe()).run_id != first_run
        await handle.signal(JobWorkflow.close_job)
        await handle.terminate()


async def test_codec_round_trip_and_ciphertext():
    codec = EncryptionCodec(base64.urlsafe_b64encode(os.urandom(32)).decode())
    original = [Payload(metadata={"encoding": b"json/plain"}, data=b'{"cv": "secret"}')]
    encoded = await codec.encode(original)
    assert b"secret" not in encoded[0].data
    assert encoded[0].metadata["encoding"] == b"binary/encrypted"
    assert await codec.decode(encoded) == original


def test_parse_json_takes_the_object_from_prose():
    assert parse_json('Sure! ```json\n{"score": 80}\n``` done') == {"score": 80}
