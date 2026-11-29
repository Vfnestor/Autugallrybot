
import logging

from telegram import Update
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler
)

from app.keyboards.user import main_menu

logger = logging.getLogger(__name__)


WELCOME_TEXT = """
📸 به سامانه مسابقات هفتگی عکاسی خوش آمدید.

اینجا جایی برای نمایش نگاه هنری،
خلاقیت و روایت تصویری شماست.

🎯 امکانات سامانه:

• شرکت در مسابقات هفتگی
• ارسال حداکثر سه عکس
• مشاهده پروفایل شخصی
• مشاهده آرشیو آثار
• بررسی افتخارات و رتبه‌ها
• دنبال‌کردن نتایج مسابقات

برای شروع یکی از گزینه‌های زیر را انتخاب کنید.
"""


async def start_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if not user:
        return

    db = context.application.bot_data["db"]

    await db.execute(
        """
        INSERT INTO users (
            telegram_id,
            username,
            first_name,
            last_name
        )
        VALUES ($1, $2, $3, $4)

        ON CONFLICT (telegram_id)
        DO UPDATE SET

            username = EXCLUDED.username,

            first_name = EXCLUDED.first_name,

            last_name = EXCLUDED.last_name,

            updated_at = NOW()
        """,

        user.id,
        user.username,
        user.first_name,
        user.last_name
    )

    await update.effective_message.reply_text(
        WELCOME_TEXT,
        reply_markup=main_menu()
    )

    logger.info(
        "User started bot: %s",
        user.id
    )


async def menu_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    action = query.data.split(":", 1)[1]

    messages = {

        "profile":
            "👤 بخش پروفایل کاربران\n\n"
            "این قسمت در فاز دوم فعال خواهد شد.",

        "contest":
            "📸 بخش مسابقه هفتگی\n\n"
            "سیستم ثبت‌نام و ارسال آثار در فاز سوم فعال می‌شود.",

        "leaderboard":
            "🏆 جدول رتبه‌بندی سالانه در فاز پنجم فعال می‌شود.",

        "gallery":
            "🖼 گالری افتخارات در فاز پنجم فعال می‌شود.",

        "archive":
            "📚 آرشیو مسابقات در فاز پنجم فعال می‌شود.",

        "my_photos":
            "📷 آرشیو شخصی آثار در فاز سوم و پنجم تکمیل می‌شود.",

        "rules":
            "📜 قوانین مسابقه:\n\n"
            "۱. هر شرکت‌کننده حداکثر سه عکس ارسال می‌کند.\n"
            "۲. ارسال آثار از شنبه تا سه‌شنبه است.\n"
            "۳. چهارشنبه روز داوری است.\n"
            "۴. پنجشنبه نتایج اعلام می‌شود.\n"
            "۵. جمعه گفت‌وگوی آزاد برقرار است.",

        "help":
            "ℹ️ برای شرکت در مسابقات ابتدا پروفایل خود را تکمیل کنید.\n"
            "سایر امکانات به‌تدریج فعال خواهند شد."

    }

    message = messages.get(
        action,
        "این بخش هنوز فعال نشده است."
    )

    await query.message.reply_text(message)


def register_start_handlers(application):

    application.add_handler(
        CommandHandler("start", start_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            menu_callback,
            pattern=r"^menu:"
        )
    )
