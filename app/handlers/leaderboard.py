from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from app.keyboards.leaderboard import leaderboard_keyboard
from app.services.awards_service import AwardsService, current_jalali_year


MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
BOARD_SIZE = 15


async def _show(update: Update, context: ContextTypes.DEFAULT_TYPE, year):
    query = update.callback_query
    await query.answer()

    if update.effective_chat.type != "private":
        await query.message.reply_text(
            "برای مشاهده رتبه‌بندی به گفت‌وگوی خصوصی ربات مراجعه کنید."
        )
        return

    service = AwardsService(context.application.bot_data["db"])
    years = await service.list_years()
    rows = await service.get_leaderboard(year, limit=BOARD_SIZE)

    if not rows:
        text = f"🏆 رتبه‌بندی سالانه {year}\n\nهنوز امتیازی برای این سال ثبت نشده است."
        await query.message.reply_text(
            text, reply_markup=leaderboard_keyboard(year, years)
        )
        return

    titles = await service.get_titles([row["user_id"] for row in rows])

    lines = [f"🏆 رتبه‌بندی سالانه {year}", ""]
    for row in rows:
        marker = MEDALS.get(row["pos"], f"{row['pos']}.")
        line = f"{marker} {row['artistic_name'] or '—'} — {row['total_points']} امتیاز"
        user_titles = titles.get(row["user_id"])
        if user_titles:
            line += "\n    " + " | ".join(user_titles)
        lines.append(line)

    mine = await service.get_user_position(year, update.effective_user.id)
    lines.append("")
    if mine:
        lines.append(f"📍 رتبه شما: {mine['pos']} با {mine['total_points']} امتیاز")
    else:
        lines.append("📍 شما هنوز در این سال امتیازی ندارید.")

    await query.message.reply_text(
        "\n".join(lines), reply_markup=leaderboard_keyboard(year, years)
    )


async def show_current_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _show(update, context, current_jalali_year())


async def show_year_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    year = int(update.callback_query.data.split(":")[1])
    await _show(update, context, year)


def register_leaderboard_handlers(application):
    # Must be registered before the generic "menu:" handler in start.py.
    application.add_handler(
        CallbackQueryHandler(show_current_leaderboard, pattern=r"^menu:leaderboard$")
    )
    application.add_handler(
        CallbackQueryHandler(show_year_leaderboard, pattern=r"^lb:\d{4}$")
    )