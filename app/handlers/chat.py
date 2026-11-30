from datetime import datetime

from telegram.ext import MessageHandler, filters

from app.config import Config, logger


def is_chat_open(now=None):
    now = now or datetime.now(Config.TIMEZONE)

    # Friday: open all day.
    if now.weekday() == 4:
        return True

    open_hour = Config.CHAT_OPEN_HOUR
    close_hour = Config.CHAT_CLOSE_HOUR

    # Normal window, e.g. 17 -> 24 (24 means midnight at end of the day).
    if open_hour < close_hour:
        return open_hour <= now.hour < close_hour

    # Overnight window, e.g. 20 -> 2.
    return now.hour >= open_hour or now.hour < close_hour


async def is_group_admin(update, context):
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat:
        return False
    try:
        member = await context.bot.get_chat_member(chat_id=chat.id, user_id=user.id)
        return member.status in ("administrator", "creator")
    except Exception as error:
        logger.warning("Could not check admin status: %s", error)
        return False


async def group_chat_control(update, context):
    message = update.effective_message
    user = update.effective_user
    if not message or not user or user.is_bot:
        return
    if user.id in Config.ADMIN_IDS:
        return
    if is_chat_open() or await is_group_admin(update, context):
        return
    try:
        await message.delete()
    except Exception:
        logger.exception("Could not delete group message")


def register_chat_handlers(application):
    if Config.CHAT_GROUP_ID is None:
        logger.warning("CHAT_GROUP_ID is not configured. Group moderation is disabled.")
        return

    application.add_handler(
        MessageHandler(
            filters.Chat(chat_id=Config.CHAT_GROUP_ID)
            & filters.ChatType.GROUPS
            & ~filters.COMMAND,
            group_chat_control,
        )
    )