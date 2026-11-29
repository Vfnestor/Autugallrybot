
# این importها را به ابتدای app/handlers/contest.py اضافه کن

from datetime import datetime

from telegram.ext import CommandHandler

from app.config import Config

from telegram import Update
from telegram.ext import (
    ContextTypes,
    CallbackQueryHandler
)

from app.services.contest_service import ContestService
from app.services.profile_service import ProfileService
from app.keyboards.contest import contest_menu
from app.keyboards.user import main_menu


async def show_contest(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    if update.effective_chat.type != "private":

        await query.message.reply_text(
            "برای شرکت در مسابقه به گفت‌وگوی خصوصی ربات مراجعه کنید."
        )

        return

    db = context.application.bot_data["db"]

    service = ContestService(db)

    contest = await service.get_active_contest()

    if not contest:

        await query.message.reply_text(
            "📭 در حال حاضر مسابقه فعالی برای ارسال آثار وجود ندارد.\n\n"
            "منتظر اعلام مسابقه بعدی باشید.",
            reply_markup=main_menu()
        )

        return

    count = await service.get_user_photo_count(
        contest["id"],
        update.effective_user.id
    )

    remaining = max(
        0,
        3 - count["total"]
    )

    text = f"""
📸 مسابقه هفتگی عکاسی

🏆 {contest['title']}

🎯 موضوع مسابقه:
{contest['theme']}

📝 توضیحات:
{contest['description'] or 'توضیحی ثبت نشده است.'}

📜 قوانین:
{contest['rules'] or 'قوانین عمومی مسابقات اجرا می‌شود.'}

📷 عکس‌های ارسال‌شده: {count['total']} از ۳

📌 ظرفیت باقی‌مانده: {remaining}

⏳ پایان مهلت:
{contest['submissions_close_at'].strftime('%Y/%m/%d - %H:%M')}
"""

    await query.message.reply_text(
        text,
        reply_markup=contest_menu()
    )


async def join_contest(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    if update.effective_chat.type != "private":

        await query.message.reply_text(
            "ثبت‌نام فقط از طریق گفت‌وگوی خصوصی ربات انجام می‌شود."
        )

        return

    db = context.application.bot_data["db"]

    contest_service = ContestService(db)

    profile_service = ProfileService(db)

    complete = await profile_service.is_profile_complete(
        update.effective_user.id
    )

    if not complete:

        await query.message.reply_text(
            "⚠️ برای شرکت در مسابقه ابتدا پروفایل خود را تکمیل کنید.\n\n"
            "از منوی اصلی وارد بخش پروفایل شوید."
        )

        return

    contest = await contest_service.get_active_contest()

    if not contest:

        await query.message.reply_text(
            "در حال حاضر مسابقه فعالی وجود ندارد."
        )

        return

    try:

        await contest_service.join_contest(
            contest["id"],
            update.effective_user.id
        )

        await query.message.reply_text(
            "🎉 شما با موفقیت وارد مسابقه شدید!\n\n"
            "اکنون می‌توانید حداکثر سه عکس ارسال کنید.",
            reply_markup=contest_menu()
        )

    except ValueError as error:

        await query.message.reply_text(
            f"⚠️ {error}"
        )


async def contest_home(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    await query.message.reply_text(
        "🏠 منوی اصلی مسابقات",
        reply_markup=main_menu()
    )


def register_contest_handlers(application):

    application.add_handler(
        CallbackQueryHandler(
            show_contest,
            pattern=r"^menu:contest$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            join_contest,
            pattern=r"^contest:join$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            contest_home,
            pattern=r"^contest:home$"
        )
    )
