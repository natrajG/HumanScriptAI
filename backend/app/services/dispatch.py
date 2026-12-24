"""Background dispatch abstraction (Celery in production; overridable for tests)."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

PRIORITY = {"high": 8, "normal": 5, "low": 2}


class Dispatcher:
    async def workflow(self, run_id: uuid.UUID, priority: str = "normal") -> None:
        from app.workers.celery_app import workflow_task

        workflow_task.apply_async(args=[str(run_id)], priority=PRIORITY[priority])

    async def document(self, document_id: uuid.UUID) -> None:
        from app.workers.celery_app import process_document_task

        process_document_task.apply_async(args=[str(document_id)], priority=PRIORITY["high"])

    async def export(self, export_id: uuid.UUID) -> None:
        from app.workers.celery_app import export_task

        export_task.apply_async(args=[str(export_id)], priority=PRIORITY["high"])

    async def rewrite(self, job_id: str, priority: str = "high") -> None:
        from app.workers.celery_app import paper_rewrite_task

        paper_rewrite_task.apply_async(args=[job_id], priority=PRIORITY[priority])

    async def assessment(self, job_id: uuid.UUID) -> None:
        from app.workers.celery_app import assessment_task

        assessment_task.apply_async(args=[str(job_id)], priority=PRIORITY["normal"])


class InlineDispatcher(Dispatcher):
    """Runs jobs in-process (tests / single-process dev)."""

    def __init__(self, runner: Callable[[str, uuid.UUID], Awaitable[None]]):
        self.runner = runner

    async def workflow(self, run_id, priority="normal"):
        await self.runner("workflow", run_id)

    async def document(self, document_id):
        await self.runner("document", document_id)

    async def export(self, export_id):
        await self.runner("export", export_id)

    async def rewrite(self, job_id, priority="high"):
        await self.runner("rewrite", job_id)

    async def assessment(self, job_id):
        await self.runner("assessment", job_id)


_dispatcher: Dispatcher = Dispatcher()


def get_dispatcher() -> Dispatcher:
    return _dispatcher


def set_dispatcher(d: Dispatcher) -> None:
    global _dispatcher
    _dispatcher = d
