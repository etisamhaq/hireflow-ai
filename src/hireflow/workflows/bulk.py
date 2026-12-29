"""Import a folder of CVs: one heartbeating activity reads them, then every candidate's
workflow is started in parallel (Update-With-Start, so re-running the import adds no duplicates).
"""

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from hireflow.activities import services, temporal_ops
    from hireflow.activities.temporal_ops import candidate_id_for
    from hireflow.shared import Application, BulkImportInput, BulkImportResult


@workflow.defn
class BulkImportWorkflow:
    def __init__(self) -> None:
        self.progress = "reading CVs"

    @workflow.run
    async def run(self, data: BulkImportInput) -> BulkImportResult:
        cvs = await workflow.execute_activity(
            services.parse_cv_folder,
            data.folder,
            start_to_close_timeout=timedelta(minutes=10),
            # No heartbeat for 10 s = the worker is gone: retry elsewhere, from the last file.
            heartbeat_timeout=timedelta(seconds=10),
            retry_policy=RetryPolicy(maximum_attempts=5),
            summary=f"parse CVs in {data.folder}",
        )
        self.progress = f"submitting {len(cvs)} applications"
        receipts = await asyncio.gather(*[
            workflow.execute_activity(
                temporal_ops.submit_application,
                args=[
                    Application(data.job_id, candidate_id_for(data.job_id, cv.email), cv.name,
                                cv.email, cv.cv_text),
                    data.timing,
                    data.use_nexus,
                ],
                start_to_close_timeout=timedelta(seconds=60),
                summary=f"apply: {cv.name}",
            )
            for cv in cvs
        ])
        self.progress = "done"
        return BulkImportResult(
            imported=sum(not r.duplicate for r in receipts),
            duplicates=sum(r.duplicate for r in receipts),
            files=[cv.file for cv in cvs],
        )

    @workflow.query
    def status(self) -> str:
        return self.progress
