
import re
import logging

from telegram import Update
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    CallbackQueryHandler,
    MessageHandler,
    CommandHandler,
    filters
)

from app.services.profile_service import ProfileService
from app.keyboards.profile import cancel_registration_keyboard


logger = logging.getLogger(__name__)


ARTISTIC_NAME, FULL_NAME, AGE, EMAIL = range(4)


def valid_name(value):

    value = value.strip()

    return (
        2 <= len(value) <= 80
        and not value.startswith("/")
    )


def valid_email(value):

    pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

    return bool(re.match(pattern, value.strip()))


async def start_registration(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    if update.effective_chat.type != "private":
        await query.answer(
            "ثبت‌نام فقط در گفت‌وگوی خصوصی ربات امکان‌پذیر است.",
            show_alert=True
        )
        return ConversationHandler.END

    await query.answer()

    db = context.application.bot_data["db"]

    service = ProfileService(db)

    await service.create_or_update_user(update.effective_user)

    existing = await service.get_profile(
        update.effective_user.id
    )

    context.user_data["registration_data"] = {}

    if query.data == "profile:edit" and existing:

        context.user_data["registration_data"] = {
            "editing": True
        }

        intro = (
            "✏️ ویرایش پروفایل\n\n"
            "اطلاعات را دوباره وارد کنید.\n"
            "اطلاعات قبلی فقط در صورت تکمیل موفق "
            "فرآیند جایگزین می‌شوند."
        )

    else:

        context.user_data["registration_data"] = {
            "editing": False
        }

        intro = (
            "📝 ثبت‌نام در مسابقات عکاسی\n\n"
            "برای ساخت پروفایل اختصاصی، "
            "به چند سؤال پاسخ دهید."
        )

    await query.message.reply_text(
        intro + "\n\n🎨 لطفاً نام هنری خود را وارد کنید:",
        reply_markup=cancel_registration_keyboard()
    )

    return ARTISTIC_NAME


async def receive_artistic_name(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    value = update.message.text.strip()

    if not valid_name(value):

        await update.message.reply_text(
            "❌ نام هنری باید بین ۲ تا ۸۰ کاراکتر باشد."
        )

        return ARTISTIC_NAME

    context.user_data["registration_data"]["artistic_name"] = value

    await update.message.reply_text(
        "📝 نام و نام خانوادگی خود را وارد کنید:"
    )

    return FULL_NAME


async def receive_full_name(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    value = update.message.text.strip()

    if not valid_name(value):

        await update.message.reply_text(
            "❌ لطفاً نام و نام خانوادگی معتبر وارد کنید."
        )

        return FULL_NAME

    context.user_data["registration_data"]["full_name"] = value

    await update.message.reply_text(
        "🎂 سن خود را به عدد وارد کنید:"
    )

    return AGE


async def receive_age(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    value = update.message.text.strip()

    if not value.isdigit():

        await update.message.reply_text(
            "❌ سن باید به صورت عدد وارد شود."
        )

        return AGE

    age = int(value)

    if not 13 <= age <= 120:

        await update.message.reply_text(
            "❌ سن باید بین ۱۳ تا ۱۲۰ سال باشد."
        )

        return AGE

    context.user_data["registration_data"]["age"] = age

    await update.message.reply_text(
        "📧 آدرس ایمیل خود را وارد کنید:"
    )

    return EMAIL


async def receive_email(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    email = update.message.text.strip().lower()

    if not valid_email(email):

        await update.message.reply_text(
            "❌ ایمیل معتبر نیست.\n"
            "مثال: name@example.com"
        )

        return EMAIL

    data = context.user_data.get(
        "registration_data",
        {}
    )

    db = context.application.bot_data["db"]

    service = ProfileService(db)

    try:

        await service.save_profile(
            telegram_id=update.effective_user.id,
            artistic_name=data["artistic_name"],
            full_name=data["full_name"],
            age=data["age"],
            email=email
        )

    except Exception:

        logger.exception("Profile save failed")

        await update.message.reply_text(
            "⚠️ ذخیره اطلاعات با مشکل مواجه شد.\n"
            "لطفاً دوباره تلاش کنید."
        )

        return ConversationHandler.END

    context.user_data.pop("registration_data", None)

    await update.message.reply_text(
        "🎉 ثبت‌نام شما با موفقیت انجام شد!\n\n"
        "پروفایل اختصاصی شما ایجاد شد.\n"
        "اکنون می‌توانید در مسابقات هفتگی شرکت کنید."
    )

    logger.info(
        "Profile completed: %s",
        update.effective_user.id
    )

    return ConversationHandler.END


async def cancel_registration(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    if query:
        await query.answer()

        await query.message.reply_text(
            "❌ فرآیند ثبت‌نام لغو شد."
        )

    else:

        await update.effective_message.reply_text(
            "❌ فرآیند ثبت‌نام لغو شد."
        )

    context.user_data.pop("registration_data", None)

    return ConversationHandler.END


def register_registration_handlers(application):

    conversation = ConversationHandler(

        entry_points=[
            CallbackQueryHandler(
                start_registration,
                pattern=r"^profile:(register|edit)$"
            )
        ],

        states={

            ARTISTIC_NAME: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    receive_artistic_name
                )
            ],

            FULL_NAME: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    receive_full_name
                )
            ],

            AGE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    receive_age
                )
            ],

            EMAIL: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    receive_email
                )
            ]

        },

        fallbacks=[

            CommandHandler(
                "cancel",
                cancel_registration
            ),

            CallbackQueryHandler(
                cancel_registration,
                pattern=r"^profile:cancel$"
            )

        ],

        allow_reentry=True,

        per_chat=True,

        per_user=True

    )

    application.add_handler(conversation)
