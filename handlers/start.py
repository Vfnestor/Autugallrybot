
import logging

from telegram import Update
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler
)

from app.keyboards.user import main_menu
from app.keyboards.profile import profile_menu
from app.services.profile_service import ProfileService


logger = logging.getLogger(__name__)


WELCOME_TEXT = """
📸 به سامانه مسابقات هفتگی عکاسی خوش آمدید.

اینجا جایی برای نمایش نگاه هنری،
خلاقیت و روایت تصویری شماست.

🎯 امکانات سامانه:

• شرکت در مسابقات هفتگی
• ارسال حداکثر سه عکس
• پروفایل اختصاصی عکاس
• مشاهده آرشیو آثار
• مشاهده افتخارات و رتبه‌ها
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

    service = ProfileService(db)

    await service.create_or_update_user(user)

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

    if action == "profile":

        db = context.application.bot_data["db"]

        service = ProfileService(db)

        profile = await service.get_profile(
            update.effective_user.id
        )

        complete = await service.is_profile_complete(
            update.effective_user.id
        )

        if profile:

            text = service.format_profile(profile)

            if complete:
                text += "\n\n✅ وضعیت ثبت‌نام: تکمیل شده"
            else:
                text += "\n\n⚠️ وضعیت ثبت‌نام: ناقص"

        else:

            text = (
                "👤 هنوز پروفایلی ندارید.\n\n"
                "برای شرکت در مسابقات ابتدا ثبت‌نام کنید."
            )

        await query.message.reply_text(
            text,
            reply_markup=profile_menu(complete)
        )

        return

    messages = {

        "contest":
            "📸 بخش مسابقه هفتگی\n\n"
            "سیستم مسابقات در فاز سوم فعال می‌شود.",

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
            "۵. گفت‌وگوی آزاد جمعه در تمام روز برقرار است.\n"
            "۶. سایر روزها گفت‌وگو از ساعت ۱۷ تا ۲۴ مجاز است.\n"
            "۷. بی‌احترامی و تخریب دیگران ممنوع است.",

        "help":
            "ℹ️ برای شرکت در مسابقات ابتدا پروفایل خود را تکمیل کنید.\n"
            "سایر امکانات به‌تدریج فعال خواهند شد."

    }

    await query.message.reply_text(
        messages.get(
            action,
            "این بخش هنوز فعال نشده است."
        )
    )


def register_start_handlers(application):

    application.add_handler(
        CommandHandler(
            "start",
            start_command
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            menu_callback,
            pattern=r"^menu:"
        )
    )
