import time

from telegram import Update
from telegram.ext import ApplicationHandlerStop, ContextTypes

from app.config import Config, logger


CACHE_TTL_SECONDS = 60
NOTICE_INTERVAL_SECONDS = 600
MAX_CACHE_SIZE = 5000

BLOCKED_NOTICE = (
    "⛔ دسترسی شما به ربات محدود شده است.\n"
    "در صورت اعتراض با مدیر در ارتباط باشید."
)

_blocked_cache = {}   # user_id -> (is_blocked, expires_at)
_notice_sent = {}     # user_id -> last notice time


def invalidate_block_cache(user_id):
    _blocked_cache.pop(user_id, None)


async def _is_blocked(db, user_id):
    now = time.monotonic()
    cached = _blocked_cache.get(user_id)
    if cached and cached[1] > now:
        return cached[0]

    value = await db.fetchval(
        "SELECT is_blocked FROM users WHERE telegram_id = $1", user_id
    )
    blocked = bool(value)

    if len(_blocked_cache) > MAX_CACHE_SIZE:
        _blocked_cache.clear()
    _blocked_cache[user_id] = (blocked, now + CACHE_TTL_SECONDS)
    return blocked


def _should_send_notice(user_id):
    now = time.monotonic()
    last = _notice_sent.get(user_id)
    if last is not None and now - last < NOTICE_INTERVAL_SECONDS:
        return False
    if len(_notice_sent) > MAX_CACHE_SIZE:
        _notice_sent.clear()
    _notice_sent[user_id] = now
    return True


async def block_guard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Runs before every other handler (group -1). Blocked users are stopped.

    Applies to private chats only; admins are never blocked. If the database
    check fails, the update is allowed through (fail-open).
    """
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat or chat.type != "private":
        return
    if user.id in Config.ADMIN_IDS:
        return

    db = context.application.bot_data.get("db")
    if db is None:
        return

    try:
        blocked = await _is_blocked(db, user.id)
    except Exception:
        logger.exception("Block check failed; allowing the update")
        return

    if not blocked:
        return

    query = update.callback_query
    try:
        if query:
            await query.answer(BLOCKED_NOTICE, show_alert=True)
        elif update.effective_message and _should_send_notice(user.id):
            await update.effective_message.reply_text(BLOCKED_NOTICE)
    except Exception:
        logger.exception("Could not send the blocked notice")

    raise ApplicationHandlerStop