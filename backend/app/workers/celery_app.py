"""Celery application. Long-running research tasks run here so API requests never block."""

import asyncio
import uuid

from celery import Celery
from celery.signals import worker_process_init
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.config import settings
from app.core.db import worker_sessionmaker
from app.core.logging import configure_logging, get_logger

celery_app = Celery("humanscriptai", broker=settings.celery_broker_url, backend=settings.celery_result_backend)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="default",
    task_routes={
        "hsai.workflow": {"queue": "ai"},
        "hsai.process_document": {"queue": "io"},
        "hsai.export": {"queue": "io"},
        "hsai.paper_rewrite": {"queue": "ai"},
        "hsai.assessment": {"queue": "io"},
    },
    task_queue_max_priority=10,
    task_default_priority=5,
    broker_transport_options={"visibility_timeout": 7200, "queue_order_strategy": "priority"},
    task_time_limit=3600,
    task_soft_time_limit=3300,
    task_always_eager=settings.celery_eager,
    result_expires=86400,
)
log = get_logger(__name__)


@worker_process_init.connect
def _init(**_):
    configure_logging()


def _run(coro_factory):
    """Each task gets a fresh event loop and NullPool engine (no cross-loop connections)."""

    async def main():
        from app.services.cache import get_redis, reset_redis

        reset_redis()  # the cached client is bound to the previous task's (closed) event loop
        sm = worker_sessionmaker()
        try:
            return await coro_factory(sm)
        finally:
            await sm.kw["bind"].dispose()
            await get_redis().aclose()
            reset_redis()

    return asyncio.run(main())


@celery_app.task(name="hsai.workflow", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True,
                 max_retries=3)
def workflow_task(self, run_id: str):
    from app.services.jobs import run_workflow

    if _run(lambda sm: run_workflow(sm, uuid.UUID(run_id))) is False:
        raise self.retry(countdown=120, max_retries=35)


@celery_app.task(name="hsai.process_document", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True,
                 max_retries=3)
def process_document_task(self, document_id: str):
    from app.services.jobs import process_document

    async def go(sm):
        async with sm() as db:
            await process_document(db, uuid.UUID(document_id))

    _run(go)


@celery_app.task(name="hsai.export", bind=True, autoretry_for=(ConnectionError,), retry_backoff=True,
                 max_retries=3)
def export_task(self, export_id: str):
    from app.services.jobs import run_export

    async def go(sm):
        async with sm() as db:
            await run_export(db, uuid.UUID(export_id))

    _run(go)


@celery_app.task(name="hsai.paper_rewrite", bind=True, soft_time_limit=7000, time_limit=7200,
                 autoretry_for=(RedisConnectionError, RedisTimeoutError), retry_backoff=5, max_retries=5)
def paper_rewrite_task(self, job_id: str):
    from app.services.paper_rewrite import run_rewrite

    if not _run(lambda sm: run_rewrite(sm, job_id)):
        # A worker lost mid-call cannot release its lease. Do not acknowledge the only redelivery.
        raise self.retry(countdown=120, max_retries=61)


@celery_app.task(name="hsai.assessment", soft_time_limit=110, time_limit=120,
                 autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=2)
def assessment_task(job_id: str):
    from app.services.assessment.jobs import run_assessment

    _run(lambda sm: run_assessment(sm, uuid.UUID(job_id)))
