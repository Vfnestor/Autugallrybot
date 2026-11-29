
from datetime import datetime

from app.config import Config


def is_chat_open():
    now = datetime.now(Config.TIMEZONE)

    # Friday: open all day.
    if now.weekday() == 4:
        return True

    # CHAT_CLOSE_HOUR=24 means midnight at the end of the day.
    return Config.CHAT_OPEN_HOUR <= now.hour < Config.CHAT_CLOSE_HOUR


async def is_group_admin(update, context):
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat:
        return False
    try:
        member = await context.bot.get_chat_member(chat_id=chat.id, user_id=user.id)
        return member.status in ("administrator", "creator")
    except Exception as error:
        from app.config import logger
        logger.warning("Could not check admin status: %s", error)
        return False


async def group_chat_control(update, context):
    message = update.effective_message
    user = update.effective_user
    if not message or not user or user.is_bot:
        return
    if await is_group_admin(update, context) or is_chat_open():
        return
    try:
        await message.delete()
    except Exception:
        from app.config import logger
        logger.exception("Could not delete group message")


def register_chat_handlers(application):
    if Config.CHAT_GROUP_ID is None:
        from app.config import logger
        logger.warning("CHAT_GROUP_ID is not configured. Group moderation is disabled.")
        return

    from telegram.ext import MessageHandler, filters
    application.add_handler(
        MessageHandler(
            filters.Chat(chat_id=Config.CHAT_GROUP_ID)
            & filters.ChatType.GROUPS
            & ~filters.COMMAND,
            group_chat_control,
        )
    )
