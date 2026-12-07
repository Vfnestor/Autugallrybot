import os

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    TypeHandler,
)

from app.handlers.group_trigger import register_group_trigger_handlers
from app.config import Config, logger
from app.database import Database
from app.handlers.access import block_guard
from app.handlers.admin import register_admin_handlers
from app.handlers.admin_awards import register_admin_awards_handlers
from app.handlers.admin_finalists import register_admin_finalist_handlers
from app.handlers.admin_schedule import register_admin_schedule_handlers
from app.handlers.admin_settings import register_admin_settings_handlers
from app.handlers.admin_users import register_admin_user_handlers
from app.handlers.chat import register_chat_handlers
from app.handlers.contest import register_contest_handlers
from app.handlers.gallery import register_gallery_handlers
from app.handlers.leaderboard import register_leaderboard_handlers
from app.handlers.profile import register_profile_handlers
from app.handlers.registration import register_registration_handlers
from app.handlers.start import register_start_handlers
from app.handlers.submissions import register_submission_handlers
from app.services.scheduler_runner import register_scheduler


async def post_init(application: Application):
    logger.info("Starting Photo Contest Bot...")
    db = Database(Config.DATABASE_URL)
    await db.connect()
    application.bot_data["db"] = db
    bot_info = await application.bot.get_me()
    logger.info("Bot connected: @%s", bot_info.username)
    logger.info("Database initialized.")


async def post_shutdown(application: Application):
    logger.info("Shutting down application...")
    db = application.bot_data.get("db")
    if db:
        await db.close()
    logger.info("Database connection closed.")


async def health_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    if not user or not message or user.id not in Config.ADMIN_IDS:
        return
    db = context.application.bot_data.get("db")
    try:
        await db.fetchval("SELECT 1")
        pool = db.pool
        await message.reply_text(
            "✅ دیتابیس سالم است.\n"
            f"اتصال‌های pool: {pool.get_size()} (آزاد: {pool.get_idle_size()})"
        )
    except Exception:
        logger.exception("Health check failed")
        await message.reply_text("❌ اتصال به دیتابیس مشکل دارد.")


async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error("Unhandled application error", exc_info=context.error)


def main():
    Config.validate()
    application = (
        Application.builder()
        .token(Config.BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    # Runs before every other handler: stops updates from blocked users.
    application.add_handler(TypeHandler(Update, block_guard), group=-1)

    # Conversation handlers must precede general callback handlers.
    register_registration_handlers(application)
    register_profile_handlers(application)
    register_admin_handlers(application)
    register_admin_finalist_handlers(application)
    register_admin_user_handlers(application)
    register_admin_settings_handlers(application)
    register_admin_awards_handlers(application)
    register_admin_schedule_handlers(application)
    register_contest_handlers(application)
    register_submission_handlers(application)
    # Before start handlers: these replace the "menu:..." placeholders.
    register_group_trigger_handlers(application)
    register_leaderboard_handlers(application)
    register_gallery_handlers(application)
    register_start_handlers(application)
    register_chat_handlers(application)
    application.add_handler(CommandHandler("health", health_command))
    application.add_error_handler(error_handler)

    # Automatic contest lifecycle (DB-backed, restart-safe).
    register_scheduler(application)

    logger.info("Bot is ready.")

    # ---------------------------------------------------------
    # اجرا: روی Render با Webhook، روی سیستم خودت با Polling
    # ---------------------------------------------------------
    render_url = os.environ.get("RENDER_EXTERNAL_URL")
    port = int(os.environ.get("PORT", "10000"))

    if render_url:
        base_url = render_url.rstrip("/")
        webhook_path = "/webhook"
        logger.info("Running with Webhook on %s%s", base_url, webhook_path)
        application.run_webhook(
            listen="0.0.0.0",
            port=port,
            url_path=webhook_path,
            webhook_url=f"{base_url}{webhook_path}",
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=False,
        )
    else:
        logger.info("RENDER_EXTERNAL_URL not set, running with Polling.")
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=False,
        )


if __name__ == "__main__":
    main()