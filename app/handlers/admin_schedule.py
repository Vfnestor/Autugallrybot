from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from app.config import logger
from app.handlers.admin import admin_only
from app.keyboards.admin import admin_menu, confirm_keyboard
from app.keyboards.admin_schedule import job_detail_keyboard, jobs_keyboard
from app.services.scheduler_service import (
    JOB_LABELS,
    STATUS_LABELS,
    SchedulerService,
)
from app.utils import format_dt_both


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _service(context):
    return SchedulerService(context.application.bot_data["db"])


@admin_only
async def jobs_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])

    rows = await _service(context).list_jobs(contest_id or None)
    if not rows:
        await update.effective_message.reply_text(
            "📭 کار زمان‌بندی‌شده‌ای برای نمایش نیست.\n"
            "(کارها هر حدود ۳۰ ثانیه از روی مسابقه‌ها ساخته می‌شوند.)",
            reply_markup=admin_menu(),
        )
        return

    scope = (
        f"مسابقه {contest_id}"
        if contest_id
        else "همه مسابقات (منتظر، در حال اجرا، ناموفق)"
    )
    lines = [f"📅 زمان‌بندی — {scope}", ""]
    items = []
    for row in rows:
        label = JOB_LABELS.get(row["job_type"], row["job_type"])
        status = STATUS_LABELS.get(row["status"], row["status"])
        lines.append(
            f"{status} | {label} | {_clip(row['contest_title'], 20)}\n"
            f"   ▶️ {format_dt_both(row['run_at'])} (#{row['id']})"
        )
        items.append((row["id"], f"{status} · {label}"))

    await update.effective_message.reply_text(
        "\n".join(lines), reply_markup=jobs_keyboard(items, contest_id)
    )


async def _show_job(update, context, job_id):
    job = await _service(context).get_job(job_id)
    if not job:
        await update.effective_message.reply_text("⚠️ کار پیدا نشد.")
        return

    label = JOB_LABELS.get(job["job_type"], job["job_type"])
    lines = [
        f"📅 کار #{job['id']} — {label}",
        f"🏆 مسابقه: {job['contest_title']} (#{job['contest_id']})",
        f"📌 وضعیت: {STATUS_LABELS.get(job['status'], job['status'])}",
        f"🕒 زمان برنامه‌ریزی: {format_dt_both(job['planned_at'])}",
        f"▶️ زمان اجرا: {format_dt_both(job['run_at'])}",
        f"🔁 تلاش: {job['attempts']} از {job['max_attempts']}",
    ]
    if job["finished_at"]:
        lines.append(f"🏁 پایان: {format_dt_both(job['finished_at'])}")
    if job["result"]:
        lines.append(f"✔️ نتیجه: {_clip(job['result'], 300)}")
    if job["last_error"]:
        lines.append(f"⚠️ خطا: {_clip(job['last_error'], 300)}")
    if job["locked_by"] and job["status"] == "running":
        lines.append(f"🖥 اجراکننده: {job['locked_by']}")

    await update.effective_message.reply_text(
        "\n".join(lines),
        reply_markup=job_detail_keyboard(job_id, job["contest_id"], job["status"]),
    )


@admin_only
async def job_detail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _show_job(update, context, int(query.data.split(":")[2]))


@admin_only
async def retry_job(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    job_id = int(query.data.split(":")[2])
    try:
        await _service(context).retry_job(job_id, update.effective_user.id)
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Job retry failed")
        await update.effective_message.reply_text("❌ اجرای مجدد با مشکل مواجه شد.")
        return
    await update.effective_message.reply_text(
        "✅ کار دوباره در صف قرار گرفت (حداکثر ۳۰ ثانیه دیگر اجرا می‌شود)."
    )
    await _show_job(update, context, job_id)


@admin_only
async def ask_disable_job(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    job_id = int(query.data.split(":")[2])
    await update.effective_message.reply_text(
        f"کار #{job_id} غیرفعال شود؟ (تا «فعال‌سازی مجدد» دستی اجرا نمی‌شود.)",
        reply_markup=confirm_keyboard(f"admin:jdisableok:{job_id}", f"admin:job:{job_id}"),
    )


@admin_only
async def confirm_disable_job(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    job_id = int(query.data.split(":")[2])
    try:
        await _service(context).disable_job(job_id, update.effective_user.id)
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Job disable failed")
        await update.effective_message.reply_text("❌ غیرفعال‌سازی با مشکل مواجه شد.")
        return
    await update.effective_message.reply_text("⛔ کار غیرفعال شد.")
    await _show_job(update, context, job_id)


def register_admin_schedule_handlers(application):
    application.add_handler(CallbackQueryHandler(jobs_list, pattern=r"^admin:jobs:\d+$"))
    application.add_handler(CallbackQueryHandler(job_detail, pattern=r"^admin:job:\d+$"))
    application.add_handler(CallbackQueryHandler(retry_job, pattern=r"^admin:jretry:\d+$"))
    application.add_handler(CallbackQueryHandler(ask_disable_job, pattern=r"^admin:jdisable:\d+$"))
    application.add_handler(CallbackQueryHandler(confirm_disable_job, pattern=r"^admin:jdisableok:\d+$"))