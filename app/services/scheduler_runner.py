import logging
import os
import socket

from telegram.ext import ContextTypes

from app.config import Config
from app.services.job_handlers import (
    HANDLERS,
    JobContext,
    JobFailure,
    SkipJob,
    notify_admins,
)
from app.services.scheduler_service import (
    JOB_LABELS,
    SchedulerService,
    retry_delay,
)


logger = logging.getLogger(__name__)

BATCH_SIZE = 5
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


async def _alert_failed(application, service, job_id):
    job = await service.get_job(job_id)
    if not job:
        return
    label = JOB_LABELS.get(job["job_type"], job["job_type"])
    await notify_admins(
        application.bot,
        f"🚨 کار زمان‌بندی «{label}» برای مسابقه «{job['contest_title']}» "
        f"(#{job['contest_id']}) پس از {job['attempts']} تلاش ناموفق ماند.\n"
        f"خطا: {_clip(job['last_error'], 300)}\n\n"
        "از پنل مدیریت ← «📅 زمان‌بندی» می‌توانید دوباره اجرا کنید.",
    )


async def _handle_failure(application, service, job, message):
    attempts = job["attempts"]
    if attempts < job["max_attempts"]:
        delay = retry_delay(attempts)
        await service.mark_retry(job["id"], message, delay)
        logger.warning(
            "Job %s failed (attempt %s); retry in %ss: %s",
            job["id"], attempts, delay, message,
        )
        return
    await service.mark_failed(job["id"], message)
    logger.error("Job %s failed permanently: %s", job["id"], message)
    await _alert_failed(application, service, job["id"])


async def _run_job(application, service, job):
    try:
        handler = HANDLERS.get(job["job_type"])
        if handler is None:
            await service.mark_failed(job["id"], "نوع کار ناشناخته است.")
            return

        ctx = JobContext(
            db=service.db,
            bot=application.bot,
            job=job,
            heartbeat=lambda: service.heartbeat(job["id"]),
        )
        try:
            result = await handler(ctx)
        except SkipJob as skip:
            await service.mark_skipped(job["id"], str(skip))
        except JobFailure as error:
            await _handle_failure(application, service, job, str(error))
        except Exception as error:
            logger.exception("Job %s crashed", job["id"])
            await _handle_failure(
                application, service, job, f"{type(error).__name__}: {error}"
            )
        else:
            await service.mark_done(job["id"], result)
    except Exception:
        # Never let bookkeeping errors escape the task; stale recovery
        # will pick the job up if its state could not be saved.
        logger.exception("Job %s bookkeeping failed", job["id"])


async def scheduler_tick(context: ContextTypes.DEFAULT_TYPE):
    db = context.application.bot_data.get("db")
    if db is None:
        return

    service = SchedulerService(db)
    try:
        recovered = await service.recover_stale()
        await service.reconcile()
        jobs = await service.claim_due(WORKER_ID, BATCH_SIZE)
    except Exception:
        logger.exception("Scheduler tick failed")
        return

    for row in recovered:
        if row["status"] == "failed":
            await _alert_failed(context.application, service, row["id"])

    for job in jobs:
        context.application.create_task(
            _run_job(context.application, service, job)
        )


def register_scheduler(application):
    if not Config.SCHEDULER_ENABLED:
        logger.warning("Scheduler is disabled (SCHEDULER_ENABLED=false).")
        return

    job_queue = application.job_queue
    if job_queue is None:
        logger.error(
            "JobQueue is unavailable; install python-telegram-bot[job-queue]."
        )
        return

    job_queue.run_repeating(
        scheduler_tick,
        interval=Config.SCHEDULER_TICK_SECONDS,
        first=15,
        name="scheduler_tick",
    )
    logger.info(
        "Scheduler started (tick every %ss, worker %s).",
        Config.SCHEDULER_TICK_SECONDS,
        WORKER_ID,
    )