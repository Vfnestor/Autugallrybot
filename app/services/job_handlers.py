import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from app.config import Config
from app.services.contest_service import ContestService
from app.services.scheduler_service import SYSTEM_ACTOR_ID
from app.utils import format_dt_both


logger = logging.getLogger(__name__)


class SkipJob(Exception):
    """The job is no longer applicable; mark it skipped (no retry)."""


class JobFailure(Exception):
    """A business failure that may succeed on retry."""


@dataclass
class JobContext:
    db: Any
    bot: Any
    job: Any
    heartbeat: Callable[[], Awaitable[None]]


async def notify_admins(bot, text):
    for admin_id in sorted(Config.ADMIN_IDS):
        try:
            await bot.send_message(chat_id=admin_id, text=text)
        except Exception:
            logger.warning("Could not notify admin %s", admin_id)


async def _load_contest(ctx):
    contest = await ContestService(ctx.db).get_contest_by_id(ctx.job["contest_id"])
    if not contest:
        raise SkipJob("مسابقه پیدا نشد.")
    return contest


async def handle_contest_start(ctx):
    contest = await _load_contest(ctx)

    if contest["status"] != "scheduled":
        raise SkipJob(f"وضعیت مسابقه «{contest['status']}» است.")
    if contest["starts_at"] > datetime.now(timezone.utc):
        raise SkipJob("زمان شروع مسابقه تغییر کرده است.")

    try:
        await ContestService(ctx.db).update_contest_status(
            contest["id"], "active", actor_id=SYSTEM_ACTOR_ID
        )
    except ValueError as error:
        raise JobFailure(str(error))

    await notify_admins(
        ctx.bot,
        f"🟢 مسابقه «{contest['title']}» (#{contest['id']}) خودکار شروع شد.\n"
        f"پایان مهلت ارسال: {format_dt_both(contest['submissions_close_at'])}",
    )
    return "مسابقه فعال شد."


async def handle_judging_start(ctx):
    contest = await _load_contest(ctx)

    if contest["status"] in ("judging", "completed", "cancelled"):
        raise SkipJob(f"وضعیت مسابقه «{contest['status']}» است.")
    if contest["status"] == "scheduled":
        raise JobFailure("مسابقه هنوز شروع نشده است.")

    due_at = contest["judging_at"] or contest["submissions_close_at"]
    if due_at > datetime.now(timezone.utc):
        raise SkipJob("زمان داوری تغییر کرده است.")

    try:
        await ContestService(ctx.db).update_contest_status(
            contest["id"], "judging", actor_id=SYSTEM_ACTOR_ID
        )
    except ValueError as error:
        raise JobFailure(str(error))

    await notify_admins(
        ctx.bot,
        f"⚖️ مسابقه «{contest['title']}» (#{contest['id']}) وارد مرحله داوری شد.\n"
        "اجرای داوری را از پنل مدیریت (صفحه مسابقه) بزنید.",
    )
    return "مسابقه وارد داوری شد."


HANDLERS = {
    "contest_start": handle_contest_start,
    "judging_start": handle_judging_start,
}