
import logging

from datetime import datetime

from telegram import Update
from telegram.ext import (
    ContextTypes,
    MessageHandler,
    filters
)

from app.config import Config

logger = logging.getLogger(__name__)


def is_chat_open():

    now = datetime.now(Config.TIMEZONE)

    # Python weekday:
    # Monday = 0
    # Tuesday = 1
    # Wednesday = 2
    # Thursday = 3
    # Friday = 4
    # Saturday = 5
    # Sunday = 6

    # Friday: open all day
    if now.weekday() == 4:
        return True

    # Other days: 17:00 to 24:00
    return now.hour >= Config.CHAT_OPEN_HOUR


async def is_group_admin(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    chat = update.effective_chat

    if not user or not chat:
        return False

    try:

        member = await context.bot.get_chat_member(
            chat_id=chat.id,
            user_id=user.id
        )

        return member.status in (
            "administrator",
            "creator"
        )

    except Exception as error:

        logger.warning(
            "Could not check admin status: %s",
            error
        )

        # Fail closed: do not grant an exemption
        return False


async def group_chat_control(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    message = update.effective_message

    if not message:
        return

    if not update.effective_user:
        return

    # Ignore bot messages
    if update.effective_user.is_bot:
        return

    # Administrators can manage the group at any time
    if await is_group_admin(update, context):
        return

    # Check allowed hours
    if is_chat_open():
        return

    try:

        await message.delete()

        logger.info(
            "Message deleted outside allowed chat hours. User: %s",
            update.effective_user.id
        )

    except Exception as error:

        logger.error(
            "Could not delete group message: %s",
            error
        )


def register_chat_handlers(application):

    if Config.CHAT_GROUP_ID is None:

        logger.warning(
            "CHAT_GROUP_ID is not configured. "
            "Group moderation is disabled."
        )

        return

    application.add_handler(

        MessageHandler(

            filters.Chat(
                chat_id=Config.CHAT_GROUP_ID
            )
            & filters.ChatType.GROUPS
            & ~filters.COMMAND,

            group_chat_control

        )

    )

    logger.info(
        "Group chat schedule enabled for group %s",
        Config.CHAT_GROUP_ID
    )
