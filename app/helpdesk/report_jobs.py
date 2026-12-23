import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException

from . import report
from .ports import CompletionGateway
from .schemas import PeriodInput, TopicsReport


REPORT_DEADLINE_SECONDS = 55
REPORT_WORKERS = 12
logger = logging.getLogger(__name__)


@dataclass
class ReportJob:
    state: Literal["pending", "running", "failed", "done"] = "pending"
    progress: str | None = None
    reason: str | None = None
    result: TopicsReport | None = None

    def update_progress(self, processed: int, total: int) -> None:
        self.progress = f"{processed}/{total}"


class ReportJobs:
    def __init__(self, gateway: CompletionGateway):
        self._gateway = gateway
        self._jobs: dict[str, ReportJob] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._executor = ThreadPoolExecutor(max_workers=REPORT_WORKERS, thread_name_prefix="reports")

    def submit(self, period: PeriodInput) -> str:
        if period.start > period.end:
            raise HTTPException(status_code=422, detail="A data inicial é posterior à data final")

        job_id = uuid4().hex
        job = self._jobs[job_id] = ReportJob()
        deadline = asyncio.get_running_loop().time() + REPORT_DEADLINE_SECONDS
        task = asyncio.create_task(self._run(job_id, job, period, deadline))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return job_id

    def get(self, job_id: str) -> ReportJob:
        job = self._jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Relatório não encontrado")
        return job

    async def close(self) -> None:
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._executor.shutdown(wait=False, cancel_futures=True)

    async def _run(self, job_id: str, job: ReportJob, period: PeriodInput, deadline: float) -> None:
        job.state = "running"
        try:
            async with asyncio.timeout_at(deadline):
                job.result = await report.topics(
                    period, self._gateway, self._executor, job.update_progress
                )
        except TimeoutError:
            job.reason = "O prazo para gerar o relatório foi excedido"
        except HTTPException as error:
            job.reason = str(error.detail)
        except Exception:
            logger.exception("Falha ao gerar relatório %s", job_id)
            job.reason = "Não foi possível gerar o relatório"

        job.state = "failed" if job.reason is not None else "done"
