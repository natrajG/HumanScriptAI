import asyncio
import hashlib
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.core.logging import get_logger
from app.core.metrics import TASKS
from app.models import AssessmentJob, AssessmentSnapshot
from app.services.assessment.indicators import ExperimentalIndicator
from app.services.assessment.quality import assess_quality
from app.services.assessment.segments import eligible_segments
from app.services.assessment.similarity import ComparisonError, eligible_for_comparison, run_comparison

log = get_logger(__name__)


async def run_assessment(sessionmaker, job_id: uuid.UUID):
    started = time.monotonic()
    async with sessionmaker() as db:
        job = await db.scalar(select(AssessmentJob).where(AssessmentJob.id == job_id).with_for_update())
        if job is None or job.status != "queued":
            return
        job.status, job.progress, job.attempts = "running", 10, job.attempts + 1
        attempt = job.attempts
        snapshot = await db.get(AssessmentSnapshot, job.snapshot_id)
        config, engine = job.configuration, job.engine
        text, segments, context = snapshot.text, snapshot.segments, snapshot.context
        expected_hash = snapshot.content_hash
        await db.commit()
    try:
        if hashlib.sha256(text.encode()).hexdigest() != expected_hash:
            raise ValueError("Assessment input integrity check failed")
        eligible = eligible_segments(segments, config["excluded_segments"])
        if engine == "indicators":
            result = await asyncio.wait_for(
                asyncio.to_thread(
                    ExperimentalIndicator().assess,
                    text,
                    eligible,
                    language=config["language"],
                    domain=config["domain"],
                    document_type=config["document_type"],
                ),
                timeout=90,
            )
        elif engine == "quality":
            result = await asyncio.wait_for(
                asyncio.to_thread(assess_quality, text, eligible, context, config, config["rubric"]), timeout=90
            )
        elif engine == "similarity":
            eligible = eligible_for_comparison(segments, config)
            result = await asyncio.wait_for(run_comparison(sessionmaker, snapshot, eligible, config), timeout=90)
        else:
            raise ValueError("Unknown assessment engine")
        result["content_hash"] = expected_hash
        eligible_ids = {s["id"] for s in eligible}
        result["excluded"] = [
            {
                "segment_id": s["id"],
                "kind": s["kind"] if s["kind"] != "prose" else "user_excluded",
                "words": s["word_count"],
            }
            for s in segments
            if s["id"] not in eligible_ids
        ]
        result["duration_seconds"] = round(time.monotonic() - started, 3)
        values = {"status": "succeeded", "result": result, "progress": 100, "error": None}
    except Exception as exc:  # noqa: BLE001 - persist terminal failure without paper text/provider payloads
        log.error("assessment_failed", job_id=str(job_id), engine=engine, error_type=type(exc).__name__)
        values = {
            "status": "failed",
            "error": str(exc) if isinstance(exc, ComparisonError) else
                     f"{type(exc).__name__}: assessment could not complete. Retry or contact support.",
        }
    async with sessionmaker() as db:
        await db.execute(
            update(AssessmentJob)
            .where(
                AssessmentJob.id == job_id,
                AssessmentJob.status == "running",
                AssessmentJob.attempts == attempt,
            )
            .values(**values, finished_at=datetime.now(UTC))
        )
        await db.commit()
    TASKS.labels(task=f"assessment_{engine}", status=values["status"]).inc()
    log.info(
        "assessment_finished",
        job_id=str(job_id),
        engine=engine,
        status=values["status"],
        duration_seconds=round(time.monotonic() - started, 3),
    )
