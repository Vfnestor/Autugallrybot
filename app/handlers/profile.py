
import logging

from telegram import Update
from telegram.ext import (
    ContextTypes,
    CallbackQueryHandler
)

from app.services.profile_service import ProfileService
from app.keyboards.profile import profile_menu
from app.keyboards.user import main_menu


logger = logging.getLogger(__name__)


async def show_profile(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    user = update.effective_user

    db = context.application.bot_data["db"]

    service = ProfileService(db)

    profile = await service.get_profile(user.id)

    if not profile:

        await query.message.reply_text(
            "👤 هنوز پروفایلی برای شما ایجاد نشده است.\n\n"
            "برای شرکت در مسابقات ابتدا ثبت‌نام کنید.",
            reply_markup=profile_menu(False)
        )

        return

    complete = await service.is_profile_complete(user.id)

    text = service.format_profile(profile)

    if complete:

        text += "\n\n✅ وضعیت ثبت‌نام: تکمیل شده"

    else:

        text += "\n\n⚠️ وضعیت ثبت‌نام: ناقص"

    await query.message.reply_text(
        text,
        reply_markup=profile_menu(complete)
    )


async def profile_home(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    await query.message.reply_text(
        "🏠 منوی اصلی مسابقات عکاسی",
        reply_markup=main_menu()
    )


def register_profile_handlers(application):

    application.add_handler(
        CallbackQueryHandler(
            show_profile,
            pattern=r"^profile:view$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            profile_home,
            pattern=r"^profile:home$"
        )
    )
