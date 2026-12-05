from datetime import datetime

from telegram.ext import MessageHandler, filters

from app.config import Config, logger
from app.services.settings_service import SettingsService


def is_chat_open(now=None, open_hour=None, close_hour=None):
    now = now or datetime.now(Config.TIMEZONE)

    # Friday: open all day.
    if now.weekday() == 4:
        return True

    if open_hour is None:
        open_hour = Config.CHAT_OPEN_HOUR
    if close_hour is None:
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


async def _current_hours(context):
    """Hours set from the admin panel (cached); env defaults on any failure."""
    db = context.application.bot_data.get("db")
    if db is None:
        return None, None
    try:
        hours = await SettingsService(db).get_chat_hours()
        return hours["open"], hours["close"]
    except Exception:
        logger.exception("Could not load chat hours; using defaults")
        return None, None


async def group_chat_control(update, context):
    message = update.effective_message
    user = update.effective_user
    if not message or not user or user.is_bot:
        return
    if user.id in Config.ADMIN_IDS:
        return

    open_hour, close_hour = await _current_hours(context)
    if is_chat_open(open_hour=open_hour, close_hour=close_hour):
        return
    if await is_group_admin(update, context):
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