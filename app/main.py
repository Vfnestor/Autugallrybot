
from telegram import Update
from telegram.ext import (
    Application,
    ContextTypes
)

from app.config import Config, logger
from app.database import Database

from app.handlers.registration import (
    register_registration_handlers
)

from app.handlers.profile import (
    register_profile_handlers
)

from app.handlers.start import (
    register_start_handlers
)

from app.handlers.chat import (
    register_chat_handlers
)


async def post_init(application: Application):

    logger.info("Starting Photo Contest Bot...")

    db = Database(Config.DATABASE_URL)

    await db.connect()

    application.bot_data["db"] = db

    bot_info = await application.bot.get_me()

    logger.info(
        "Bot connected: @%s",
        bot_info.username
    )

    logger.info("Database initialized.")


async def post_shutdown(application: Application):

    logger.info("Shutting down application...")

    db = application.bot_data.get("db")

    if db:

        await db.close()

    logger.info("Database connection closed.")


async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
):

    logger.error(
        "Unhandled application error",
        exc_info=context.error
    )


def main():

    Config.validate()

    application = (
        Application.builder()

        .token(Config.BOT_TOKEN)

        .post_init(post_init)

        .post_shutdown(post_shutdown)

        .build()
    )

    # Registration conversation must be registered
    # before general callback handlers.

    register_registration_handlers(application)

    # Profile display and navigation
    register_profile_handlers(application)

    # Main menu and start command
    register_start_handlers(application)

    # Group moderation
    register_chat_handlers(application)

    application.add_error_handler(error_handler)

    logger.info("Bot is ready.")

    application.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=False
    )


if __name__ == "__main__":

    main()
