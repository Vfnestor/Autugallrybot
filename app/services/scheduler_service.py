import logging

from app.services.audit_service import AuditService


logger = logging.getLogger(__name__)

SYSTEM_ACTOR_ID = 0
STALE_MINUTES = 10
BACKOFF_SECONDS = (60, 300, 900)

JOB_LABELS = {
    "contest_start": "🟢 شروع مسابقه",
    "judging_start": "⚖️ شروع داوری",
}

STATUS_LABELS = {
    "pending": "⏳ منتظر",
    "running": "🔄 در حال اجرا",
    "done": "✅ انجام‌شده",
    "failed": "❌ ناموفق",
    "skipped": "⏭ ردشده",
    "cancelled": "🚫 لغوشده",
    "disabled": "⛔ غیرفعال",
}


def retry_delay(attempt):
    """Seconds to wait before the next attempt (attempt is 1-based)."""
    index = min(max(attempt, 1) - 1, len(BACKOFF_SECONDS) - 1)
    return BACKOFF_SECONDS[index]


def plan_contest_jobs(contest):
    """Jobs a contest currently needs: {job_type: planned_at}."""
    status = contest["status"]
    plan = {}
    if status == "scheduled":
        plan["contest_start"] = contest["starts_at"]
    if status in ("scheduled", "active"):
        plan["judging_start"] = (
            contest["judging_at"] or contest["submissions_close_at"]
        )
    return plan


class SchedulerService:
    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    # ------------------------------------------------------------------
    # Planning (self-healing)
    # ------------------------------------------------------------------

    async def reconcile(self):
        """Align scheduled_jobs with the contests' current state."""
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                locked = await connection.fetchval(
                    "SELECT pg_try_advisory_xact_lock(hashtext('scheduler_reconcile'))"
                )
                if not locked:
                    return

                # Finished contests need no more jobs.
                await connection.execute(
                    """
                    UPDATE scheduled_jobs
                    SET status = 'cancelled', finished_at = NOW()
                    WHERE status = 'pending'
                      AND contest_id IN (
                          SELECT id FROM contests
                          WHERE status IN ('completed', 'cancelled')
                      )
                    """
                )

                contests = await connection.fetch(
                    """
                    SELECT id, status, starts_at, submissions_close_at, judging_at
                    FROM contests
                    WHERE status IN ('scheduled', 'active', 'judging')
                    """
                )
                if not contests:
                    return

                jobs = await connection.fetch(
                    """
                    SELECT id, contest_id, job_type, status, planned_at
                    FROM scheduled_jobs
                    WHERE contest_id = ANY($1::bigint[])
                    """,
                    [contest["id"] for contest in contests],
                )
                existing = {(job["contest_id"], job["job_type"]): job for job in jobs}

                for contest in contests:
                    desired = plan_contest_jobs(contest)

                    for job_type, planned in desired.items():
                        row = existing.get((contest["id"], job_type))
                        if row is None:
                            await connection.execute(
                                """
                                INSERT INTO scheduled_jobs (
                                    job_type, contest_id, planned_at, run_at
                                )
                                VALUES ($1, $2, $3, $3)
                                ON CONFLICT (contest_id, job_type) DO NOTHING
                                """,
                                job_type,
                                contest["id"],
                                planned,
                            )
                        elif (
                            row["planned_at"] != planned
                            and row["status"]
                            in ("pending", "failed", "skipped", "cancelled")
                        ):
                            # Times were edited: plan again from scratch.
                            await connection.execute(
                                """
                                UPDATE scheduled_jobs
                                SET planned_at = $2, run_at = $2,
                                    status = 'pending', attempts = 0,
                                    last_error = NULL, result = NULL,
                                    locked_by = NULL, finished_at = NULL
                                WHERE id = $1
                                  AND status IN ('pending', 'failed',
                                                 'skipped', 'cancelled')
                                """,
                                row["id"],
                                planned,
                            )
                        elif row["status"] == "cancelled":
                            await connection.execute(
                                """
                                UPDATE scheduled_jobs
                                SET status = 'pending',
                                    run_at = GREATEST($2, NOW()),
                                    attempts = 0, last_error = NULL,
                                    finished_at = NULL
                                WHERE id = $1 AND status = 'cancelled'
                                """,
                                row["id"],
                                planned,
                            )

                    # Jobs the contest no longer needs.
                    for (contest_id, job_type), row in existing.items():
                        if (
                            contest_id == contest["id"]
                            and job_type not in desired
                            and row["status"] == "pending"
                        ):
                            await connection.execute(
                                """
                                UPDATE scheduled_jobs
                                SET status = 'cancelled', finished_at = NOW()
                                WHERE id = $1 AND status = 'pending'
                                """,
                                row["id"],
                            )

    # ------------------------------------------------------------------
    # Execution lifecycle
    # ------------------------------------------------------------------

    async def recover_stale(self):
        """Put jobs of a dead worker back in the queue (or fail them)."""
        return await self.db.fetch(
            """
            UPDATE scheduled_jobs
            SET status = CASE WHEN attempts >= max_attempts
                              THEN 'failed' ELSE 'pending' END,
                run_at = NOW(),
                locked_by = NULL,
                last_error = 'اجرا قطع شد (heartbeat منقضی)',
                finished_at = CASE WHEN attempts >= max_attempts
                                   THEN NOW() ELSE NULL END
            WHERE status = 'running'
              AND heartbeat_at < NOW() - make_interval(mins => $1)
            RETURNING id, status
            """,
            STALE_MINUTES,
        )

    async def claim_due(self, worker_id, limit):
        """Atomically take due jobs; safe with several workers."""
        return await self.db.fetch(
            """
            WITH due AS (
                SELECT id FROM scheduled_jobs
                WHERE status = 'pending' AND run_at <= NOW()
                ORDER BY run_at, id
                LIMIT $1
                FOR UPDATE SKIP LOCKED
            )
            UPDATE scheduled_jobs AS j
            SET status = 'running',
                attempts = j.attempts + 1,
                locked_by = $2,
                started_at = NOW(),
                heartbeat_at = NOW()
            FROM due
            WHERE j.id = due.id
            RETURNING j.*
            """,
            limit,
            worker_id,
        )

    async def heartbeat(self, job_id):
        await self.db.execute(
            """
            UPDATE scheduled_jobs SET heartbeat_at = NOW()
            WHERE id = $1 AND status = 'running'
            """,
            job_id,
        )

    async def mark_done(self, job_id, result):
        await self.db.execute(
            """
            UPDATE scheduled_jobs
            SET status = 'done', finished_at = NOW(), result = $2,
                last_error = NULL
            WHERE id = $1 AND status = 'running'
            """,
            job_id,
            (result or "")[:500],
        )

    async def mark_skipped(self, job_id, reason):
        await self.db.execute(
            """
            UPDATE scheduled_jobs
            SET status = 'skipped', finished_at = NOW(), result = $2
            WHERE id = $1 AND status = 'running'
            """,
            job_id,
            (reason or "")[:500],
        )

    async def mark_retry(self, job_id, error, delay_seconds):
        await self.db.execute(
            """
            UPDATE scheduled_jobs
            SET status = 'pending',
                run_at = NOW() + make_interval(secs => $3),
                last_error = $2,
                locked_by = NULL
            WHERE id = $1 AND status = 'running'
            """,
            job_id,
            (error or "")[:500],
            float(delay_seconds),
        )

    async def mark_failed(self, job_id, error):
        await self.db.execute(
            """
            UPDATE scheduled_jobs
            SET status = 'failed', finished_at = NOW(), last_error = $2
            WHERE id = $1 AND status = 'running'
            """,
            job_id,
            (error or "")[:500],
        )

    # ------------------------------------------------------------------
    # Admin views and actions
    # ------------------------------------------------------------------

    async def list_jobs(self, contest_id=None, limit=10):
        if contest_id:
            return await self.db.fetch(
                """
                SELECT j.id, j.job_type, j.status, j.run_at, j.attempts,
                       j.contest_id, c.title AS contest_title
                FROM scheduled_jobs j
                JOIN contests c ON c.id = j.contest_id
                WHERE j.contest_id = $1
                ORDER BY j.planned_at, j.id
                LIMIT $2
                """,
                contest_id,
                limit,
            )
        return await self.db.fetch(
            """
            SELECT j.id, j.job_type, j.status, j.run_at, j.attempts,
                   j.contest_id, c.title AS contest_title
            FROM scheduled_jobs j
            JOIN contests c ON c.id = j.contest_id
            WHERE j.status IN ('pending', 'running', 'failed')
            ORDER BY CASE j.status
                         WHEN 'failed' THEN 0
                         WHEN 'running' THEN 1
                         ELSE 2
                     END,
                     j.run_at, j.id
            LIMIT $1
            """,
            limit,
        )

    async def get_job(self, job_id):
        return await self.db.fetchrow(
            """
            SELECT j.*, c.title AS contest_title, c.status AS contest_status
            FROM scheduled_jobs j
            JOIN contests c ON c.id = j.contest_id
            WHERE j.id = $1
            """,
            job_id,
        )

    async def retry_job(self, job_id, actor_id):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    UPDATE scheduled_jobs
                    SET status = 'pending',
                        run_at = GREATEST(planned_at, NOW()),
                        attempts = 0, last_error = NULL, result = NULL,
                        locked_by = NULL, finished_at = NULL
                    WHERE id = $1
                      AND status IN ('failed', 'skipped', 'cancelled', 'disabled')
                    RETURNING id, contest_id, job_type
                    """,
                    job_id,
                )
                if not row:
                    raise ValueError("این کار قابل اجرای مجدد نیست.")
                await self.audit.log(
                    actor_id,
                    "schedule.retry",
                    "scheduled_job",
                    job_id,
                    {"contest_id": row["contest_id"], "job_type": row["job_type"]},
                    connection=connection,
                )
                return row

    async def disable_job(self, job_id, actor_id):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    UPDATE scheduled_jobs
                    SET status = 'disabled', finished_at = NOW()
                    WHERE id = $1 AND status IN ('pending', 'failed')
                    RETURNING id, contest_id, job_type
                    """,
                    job_id,
                )
                if not row:
                    raise ValueError("این کار قابل غیرفعال‌سازی نیست.")
                await self.audit.log(
                    actor_id,
                    "schedule.disable",
                    "scheduled_job",
                    job_id,
                    {"contest_id": row["contest_id"], "job_type": row["job_type"]},
                    connection=connection,
                )
                return row