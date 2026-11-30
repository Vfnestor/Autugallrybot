import asyncio
import io
import json
import logging

import asyncpg
from PIL import Image, ImageOps

from app.config import Config
from app.services.audit_service import AuditService
from app.services.finalist_service import FinalistService
from app.services.judging.base import (
    AllProvidersUnavailableError,
    JudgeError,
    ProviderUnavailableError,
)
from app.services.judging.factory import build_providers
from app.services.judging.scoring import (
    CRITERIA,
    DEFAULT_WEIGHTS,
    SETTINGS_KEY,
    compute_final_score,
    normalize_weights,
)


logger = logging.getLogger(__name__)

STALE_RUN_MINUTES = 10
MAX_CONSECUTIVE_FAILURES = 5


class RateLimiter:
    """Spaces requests so that at most `per_minute` calls start per minute."""

    def __init__(self, per_minute):
        self.interval = 60.0 / max(1, per_minute)
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self):
        async with self._lock:
            loop = asyncio.get_running_loop()
            start = max(loop.time(), self._next)
            delay = start - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next = start + self.interval


def prepare_image(data, max_side):
    """Re-encode as a bounded-size JPEG to reduce upload size and API cost."""
    with Image.open(io.BytesIO(data)) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    image.thumbnail((max_side, max_side))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85, optimize=True)
    return buffer.getvalue()


class JudgingService:
    def __init__(self, db, bot):
        self.db = db
        self.bot = bot
        self.audit = AuditService(db)
        self.providers = []
        self.limiter = RateLimiter(Config.AI_REQUESTS_PER_MINUTE)
        self._actor_id = None
        self._disabled = set()
        self._stop_reason = None
        self._succeeded = 0
        self._failed = 0
        self._consecutive_failures = 0

    # ------------------------------------------------------------------
    # Settings and status
    # ------------------------------------------------------------------

    async def get_weights(self):
        raw = await self.db.fetchval(
            "SELECT setting_value FROM system_settings WHERE setting_key = $1",
            SETTINGS_KEY,
        )
        if not raw:
            return normalize_weights(DEFAULT_WEIGHTS)
        try:
            return normalize_weights(json.loads(raw))
        except (ValueError, TypeError):
            logger.warning("Invalid judging_weights setting; using defaults.")
            return normalize_weights(DEFAULT_WEIGHTS)

    async def count_by_status(self, contest_id):
        rows = await self.db.fetch(
            """
            SELECT judging_status, COUNT(*) AS total
            FROM submissions
            WHERE contest_id = $1 AND status = 'submitted'
            GROUP BY judging_status
            """,
            contest_id,
        )
        counts = {"pending": 0, "processing": 0, "done": 0, "failed": 0}
        for row in rows:
            counts[row["judging_status"]] = row["total"]
        return counts

    async def get_status(self, contest_id):
        counts = await self.count_by_status(contest_id)
        last_run = await self.db.fetchrow(
            """
            SELECT id, status, total, succeeded, failed, note,
                   started_at, finished_at
            FROM judging_runs
            WHERE contest_id = $1
            ORDER BY id DESC
            LIMIT 1
            """,
            contest_id,
        )
        return counts, last_run

    # ------------------------------------------------------------------
    # Run lifecycle
    # ------------------------------------------------------------------

    async def start_run(self, contest_id, actor_id):
        """Validate and register a run. Raises ProviderConfigError/ValueError."""
        self.providers = build_providers()
        self._actor_id = actor_id

        try:
            async with self.db.pool.acquire() as connection:
                async with connection.transaction():
                    contest = await connection.fetchrow(
                        "SELECT status FROM contests WHERE id = $1 FOR UPDATE",
                        contest_id,
                    )
                    if not contest:
                        raise ValueError("مسابقه پیدا نشد.")
                    if contest["status"] != "judging":
                        raise ValueError(
                            "داوری فقط برای مسابقه در وضعیت «در حال داوری» ممکن است."
                        )

                    # A run without a recent heartbeat is considered dead.
                    await connection.execute(
                        """
                        UPDATE judging_runs
                        SET status = 'interrupted', finished_at = NOW(),
                            note = 'اجرای قطع‌شده (heartbeat منقضی)'
                        WHERE contest_id = $1 AND status = 'running'
                          AND heartbeat_at < NOW() - make_interval(mins => $2)
                        """,
                        contest_id,
                        STALE_RUN_MINUTES,
                    )

                    running = await connection.fetchval(
                        """
                        SELECT id FROM judging_runs
                        WHERE contest_id = $1 AND status = 'running'
                        """,
                        contest_id,
                    )
                    if running:
                        raise ValueError(
                            "یک اجرای داوری هم‌اکنون در حال انجام است."
                        )

                    # No live run: anything left 'processing' was interrupted.
                    await connection.execute(
                        """
                        UPDATE submissions SET judging_status = 'pending'
                        WHERE contest_id = $1 AND judging_status = 'processing'
                        """,
                        contest_id,
                    )

                    total = await connection.fetchval(
                        """
                        SELECT COUNT(*) FROM submissions
                        WHERE contest_id = $1 AND status = 'submitted'
                          AND judging_status IN ('pending', 'failed')
                        """,
                        contest_id,
                    )
                    if not total:
                        raise ValueError("اثری برای داوری باقی نمانده است.")

                    run_id = await connection.fetchval(
                        """
                        INSERT INTO judging_runs (contest_id, started_by, total)
                        VALUES ($1, $2, $3)
                        RETURNING id
                        """,
                        contest_id,
                        actor_id,
                        total,
                    )

                    await self.audit.log(
                        actor_id,
                        "judging.start",
                        "contest",
                        contest_id,
                        {
                            "run_id": run_id,
                            "total": total,
                            "providers": [p.name for p in self.providers],
                        },
                        connection=connection,
                    )
                    return run_id, total
        except asyncpg.UniqueViolationError:
            raise ValueError("یک اجرای داوری هم‌اکنون در حال انجام است.")

    async def run(self, run_id, contest_id, notify_chat_id=None):
        """Background worker. Never raises; reports the outcome to the admin."""
        try:
            await self._execute(run_id, contest_id)
            counts = await self.count_by_status(contest_id)
            remaining = counts["pending"] + counts["failed"] + counts["processing"]
            status = "completed" if remaining == 0 else "partial"
        except Exception as error:
            logger.exception("Judging run crashed: run=%s", run_id)
            self._stop_reason = f"خطای داخلی: {type(error).__name__}"
            status = "failed"

        try:
            await self._close_run(run_id, status)
            await self.audit.log(
                self._actor_id or 0,
                "judging.finish",
                "contest",
                contest_id,
                {
                    "run_id": run_id,
                    "status": status,
                    "succeeded": self._succeeded,
                    "failed": self._failed,
                    "note": self._stop_reason,
                },
            )
        except Exception:
            logger.exception("Could not close judging run %s", run_id)

        selection = None
        if status == "completed":
            selection = await self._auto_select(contest_id)

        await self._notify(notify_chat_id, contest_id, status, selection)

    async def _auto_select(self, contest_id):
        finalists = FinalistService(self.db)
        try:
            info = await finalists.select_finalists(
                contest_id, self._actor_id or 0
            )
            rows = await finalists.list_finalists(contest_id)
            return {"selected": info["selected"], "top": rows[:5]}
        except ValueError as error:
            return {"error": str(error)}
        except Exception:
            logger.exception("Automatic finalist selection failed")
            return {"error": "خطای داخلی"}

    async def _execute(self, run_id, contest_id):
        contest = await self.db.fetchrow(
            "SELECT theme FROM contests WHERE id = $1", contest_id
        )
        weights = await self.get_weights()
        rows = await self.db.fetch(
            """
            SELECT id, file_id FROM submissions
            WHERE contest_id = $1 AND status = 'submitted'
              AND judging_status IN ('pending', 'failed')
            ORDER BY id
            """,
            contest_id,
        )

        semaphore = asyncio.Semaphore(Config.AI_MAX_CONCURRENCY)
        await asyncio.gather(
            *(
                self._process(row, contest["theme"], weights, run_id, semaphore)
                for row in rows
            )
        )

    async def _close_run(self, run_id, status):
        await self.db.execute(
            """
            UPDATE judging_runs
            SET status = $2, finished_at = NOW(),
                succeeded = $3, failed = $4, note = $5
            WHERE id = $1
            """,
            run_id,
            status,
            self._succeeded,
            self._failed,
            self._stop_reason,
        )

    async def _notify(self, chat_id, contest_id, status, selection=None):
        if not chat_id:
            return
        try:
            counts = await self.count_by_status(contest_id)
            titles = {
                "completed": "✅ داوری با موفقیت کامل شد.",
                "partial": "⚠️ داوری ناقص ماند.",
                "failed": "❌ اجرای داوری با خطا متوقف شد.",
            }
            lines = [
                f"⚖️ مسابقه {contest_id}",
                titles.get(status, status),
                "",
                f"✅ داوری‌شده: {counts['done']}",
                f"❌ ناموفق: {counts['failed']}",
                f"⏳ در انتظار: {counts['pending'] + counts['processing']}",
                f"این اجرا: {self._succeeded} موفق، {self._failed} ناموفق",
            ]
            if self._stop_reason:
                lines += ["", f"توقف: {self._stop_reason}"]

            if selection:
                lines.append("")
                if "selected" in selection:
                    lines.append(f"🎯 {selection['selected']} اثر برتر انتخاب شد. ۵ اثر اول:")
                    for position, row in enumerate(selection["top"], 1):
                        lines.append(
                            f"{position}. {row['artistic_name']} — {row['final_score']} (کد {row['id']})"
                        )
                    lines += ["", "برای بررسی و اصلاح: مسابقه ← 🏅 آثار برتر."]
                else:
                    lines.append(
                        f"ℹ️ انتخاب خودکار آثار برتر انجام نشد: {selection['error']}"
                    )
            elif status != "completed":
                lines += ["", "برای ادامه از پنل مدیریت «اجرای داوری / ادامه» را بزنید."]

            await self.bot.send_message(chat_id=chat_id, text="\n".join(lines))
        except Exception:
            logger.exception("Could not send judging notification")

    # ------------------------------------------------------------------
    # Per-submission processing
    # ------------------------------------------------------------------

    async def _process(self, row, theme, weights, run_id, semaphore):
        async with semaphore:
            if self._stop_reason:
                return

            submission_id = row["id"]
            if not await self._claim(submission_id):
                return

            await self._heartbeat(run_id)

            try:
                image = await self._download_and_prepare(row["file_id"])
                result, provider = await self._judge_image(image, theme)
                await self._save_success(submission_id, result, provider, weights)
                self._succeeded += 1
                self._consecutive_failures = 0
            except AllProvidersUnavailableError as error:
                await self._release(submission_id)
                self._stop_reason = (
                    f"همه ارائه‌دهنده‌ها در دسترس نیستند ({error})"
                )
                logger.warning("Judging stopped: %s", self._stop_reason)
            except Exception as error:
                message = f"{type(error).__name__}: {error}"[:500]
                logger.warning(
                    "Judging failed for submission %s: %s", submission_id, message
                )
                await self._save_failure(submission_id, message)
                self._failed += 1
                self._consecutive_failures += 1
                if self._consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    self._stop_reason = (
                        f"{MAX_CONSECUTIVE_FAILURES} خطای پیاپی؛ تنظیمات یا سهمیه را بررسی کنید"
                    )

    async def _claim(self, submission_id):
        """Atomically take a submission; prevents duplicate judging."""
        row = await self.db.fetchrow(
            """
            UPDATE submissions
            SET judging_status = 'processing',
                judging_attempts = judging_attempts + 1
            WHERE id = $1 AND status = 'submitted'
              AND judging_status IN ('pending', 'failed')
            RETURNING id
            """,
            submission_id,
        )
        return row is not None

    async def _release(self, submission_id):
        await self.db.execute(
            """
            UPDATE submissions
            SET judging_status = 'pending',
                judging_attempts = GREATEST(judging_attempts - 1, 0)
            WHERE id = $1
            """,
            submission_id,
        )

    async def _heartbeat(self, run_id):
        await self.db.execute(
            "UPDATE judging_runs SET heartbeat_at = NOW() WHERE id = $1",
            run_id,
        )

    async def _download_and_prepare(self, file_id):
        telegram_file = await self.bot.get_file(file_id)
        data = bytes(await telegram_file.download_as_bytearray())
        return await asyncio.to_thread(
            prepare_image, data, Config.AI_IMAGE_MAX_SIDE
        )

    async def _judge_image(self, image_bytes, theme):
        last_error = None
        for provider in self.providers:
            if provider.name in self._disabled:
                continue
            try:
                result = await self._judge_with_provider(provider, image_bytes, theme)
                return result, provider
            except ProviderUnavailableError as error:
                self._disabled.add(provider.name)
                last_error = error
                logger.warning(
                    "Provider %s disabled for this run: %s", provider.name, error
                )
            except JudgeError as error:
                last_error = error
                logger.warning("Provider %s failed: %s", provider.name, error)

        if len(self._disabled) >= len(self.providers):
            raise AllProvidersUnavailableError(str(last_error))
        raise last_error

    async def _judge_with_provider(self, provider, image_bytes, theme):
        last_error = None
        for attempt in range(1, Config.AI_MAX_ATTEMPTS + 1):
            await self.limiter.wait()
            try:
                return await provider.judge(
                    image_bytes, "image/jpeg", theme, CRITERIA
                )
            except ProviderUnavailableError:
                raise
            except JudgeError as error:
                last_error = error
                if attempt < Config.AI_MAX_ATTEMPTS:
                    await asyncio.sleep(2 ** attempt)
        raise last_error

    async def _save_success(self, submission_id, result, provider, weights):
        final_score = compute_final_score(result.criteria_scores, weights)
        feedback = {
            "strengths": result.strengths,
            "weaknesses": result.weaknesses,
            "summary": result.summary,
            "weights": weights,
            "provider": provider.name,
        }
        await self.db.execute(
            """
            UPDATE submissions
            SET ai_score = $2,
                ai_criteria_scores = $3::jsonb,
                ai_feedback = $4::jsonb,
                model_version = $5,
                judged_at = NOW(),
                judging_status = 'done',
                judging_error = NULL,
                updated_at = NOW()
            WHERE id = $1
            """,
            submission_id,
            final_score,
            json.dumps(result.criteria_scores, ensure_ascii=False),
            json.dumps(feedback, ensure_ascii=False),
            result.model_version,
        )

    async def _save_failure(self, submission_id, message):
        await self.db.execute(
            """
            UPDATE submissions
            SET judging_status = 'failed', judging_error = $2,
                updated_at = NOW()
            WHERE id = $1
            """,
            submission_id,
            message,
        )