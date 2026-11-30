from telegram import Update
from telegram.ext import (
    ContextTypes,
    CallbackQueryHandler
)

from app.config import Config
from app.keyboards.contest import contest_menu
from app.keyboards.user import main_menu
from app.services.contest_service import ContestService
from app.services.profile_service import ProfileService
from app.utils import format_dt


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

    user_id = update.effective_user.id

    count = await service.get_user_photo_count(
        contest["id"],
        user_id
    )

    registered = await service.is_registered(
        contest["id"],
        user_id
    )

    max_photos = Config.MAX_PHOTOS_PER_USER

    remaining = max(
        0,
        max_photos - count["total"]
    )

    if registered:
        status_line = "✅ شما در این مسابقه ثبت‌نام کرده‌اید."
    else:
        status_line = (
            "⚠️ هنوز وارد مسابقه نشده‌اید.\n"
            "برای ارسال عکس ابتدا «ورود به مسابقه» را بزنید."
        )

    text = f"""
📸 مسابقه هفتگی عکاسی

🏆 {contest['title']}

🧾 وضعیت شما:
{status_line}

🎯 موضوع مسابقه:
{contest['theme']}

📝 توضیحات:
{contest['description'] or 'توضیحی ثبت نشده است.'}

📜 قوانین:
{contest['rules'] or 'قوانین عمومی مسابقات اجرا می‌شود.'}

📷 عکس‌های ارسال‌شده: {count['total']} از {max_photos}

📌 ظرفیت باقی‌مانده: {remaining}

⏳ پایان مهلت:
{format_dt(contest['submissions_close_at'])}
"""

    await query.message.reply_text(
        text,
        reply_markup=contest_menu(registered)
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
            f"اکنون می‌توانید حداکثر {Config.MAX_PHOTOS_PER_USER} عکس ارسال کنید.",
            reply_markup=contest_menu(True)
        )

    except ValueError as error:

        await query.message.reply_text(
            f"⚠️ {error}"
        )


async def leave_contest(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    if update.effective_chat.type != "private":
        return

    db = context.application.bot_data["db"]

    service = ContestService(db)

    contest = await service.get_active_contest()

    if not contest:

        await query.message.reply_text(
            "در حال حاضر مسابقه فعالی وجود ندارد."
        )

        return

    try:

        await service.leave_contest(
            contest["id"],
            update.effective_user.id
        )

        await query.message.reply_text(
            "✅ ثبت‌نام شما در مسابقه لغو شد.\n"
            "هر زمان تا پایان مهلت می‌توانید دوباره وارد شوید.",
            reply_markup=contest_menu(False)
        )

    except ValueError as error:

        await query.message.reply_text(
            f"⚠️ {error}"
        )


async def send_photo_prompt(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    if update.effective_chat.type != "private":
        return

    db = context.application.bot_data["db"]

    contest = await ContestService(db).get_active_contest()

    if not contest:

        await query.message.reply_text(
            "📭 در حال حاضر امکان ارسال عکس وجود ندارد."
        )

        return

    await query.message.reply_text(
        "📷 عکس خود را همین‌جا به‌صورت «عکس» (Photo، نه File) ارسال کنید.\n\n"
        f"🎯 موضوع: {contest['theme']}\n"
        f"📌 حداکثر تعداد: {Config.MAX_PHOTOS_PER_USER} عکس\n"
        f"📦 حداکثر حجم: {Config.MAX_FILE_SIZE_MB} مگابایت"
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
            leave_contest,
            pattern=r"^contest:leave$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            send_photo_prompt,
            pattern=r"^contest:send$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            contest_home,
            pattern=r"^contest:home$"
        )
    )