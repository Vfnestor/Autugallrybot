from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from app.config import logger
from app.handlers.admin import admin_only
from app.keyboards.admin import contest_detail_keyboard
from app.services.audit_service import AuditService
from app.services.awards_service import (
    AWARD_LABELS,
    AwardsService,
    current_jalali_year,
)
from app.services.contest_service import ContestService


@admin_only
async def contest_awards(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])

    db = context.application.bot_data["db"]
    contest = await ContestService(db).get_contest_by_id(contest_id)
    if not contest:
        await update.effective_message.reply_text("⚠️ مسابقه پیدا نشد.")
        return
    if contest["status"] != "completed":
        await update.effective_message.reply_text(
            "⚠️ امتیازهای افتخاری فقط برای مسابقه پایان‌یافته ثبت می‌شود."
        )
        return

    year = current_jalali_year()
    try:
        # Idempotent: grants only what is missing (e.g. contests published
        # before awards existed).
        async with db.pool.acquire() as connection:
            async with connection.transaction():
                granted = await AwardsService.grant_for_contest(
                    connection, contest_id, year
                )
                if granted:
                    await AuditService(db).log(
                        update.effective_user.id,
                        "awards.grant",
                        "contest",
                        contest_id,
                        {"granted": granted, "year": year, "source": "admin"},
                        connection=connection,
                    )
    except Exception:
        logger.exception("Awards grant failed")
        await update.effective_message.reply_text("❌ ثبت امتیازها با مشکل مواجه شد.")
        return

    rows = await AwardsService(db).list_contest_awards(contest_id)
    if not rows:
        await update.effective_message.reply_text(
            "📭 برای این مسابقه امتیازی ثبت نشده است (آثار برتر یا رتبه‌ها وجود ندارد)."
        )
        return

    lines = [f"🏅 امتیازهای افتخاری — {contest['title']}"]
    if granted:
        lines.append(f"✅ {granted} امتیاز جدید ثبت شد (سال {year}).")
    lines.append("")
    for row in rows:
        label = AWARD_LABELS.get(row["award_type"], row["award_type"])
        rank = f"{row['final_rank']}. " if row["final_rank"] else ""
        lines.append(f"{rank}{row['artistic_name'] or '—'} — {label} — {row['points']} امتیاز")

    await update.effective_message.reply_text("\n".join(lines)[:4000])


def register_admin_awards_handlers(application):
    application.add_handler(
        CallbackQueryHandler(contest_awards, pattern=r"^admin:awards:\d+$")
    )