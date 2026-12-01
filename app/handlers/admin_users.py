from telegram import Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from app.config import Config, logger
from app.handlers.access import invalidate_block_cache
from app.handlers.admin import admin_only
from app.keyboards.admin import confirm_keyboard
from app.keyboards.admin_users import (
    KIND_LABELS,
    REPORT_STATUS_LABELS,
    SOURCE_LABELS,
    block_confirm_keyboard,
    report_detail_keyboard,
    reports_list_keyboard,
    user_abort_keyboard,
    user_profile_keyboard,
    user_reports_keyboard,
    users_home_keyboard,
    users_list_keyboard,
    users_results_keyboard,
)
from app.services.user_admin_service import UserAdminService
from app.services.violation_service import ViolationService
from app.utils import format_dt_both


SEARCH_TERM, BLOCK_REASON, BLOCK_CONFIRM, REPORT_TEXT, RESOLVE_NOTE = range(5)

STATE_KEY = "uadmin"


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _users(context):
    return UserAdminService(context.application.bot_data["db"])


def _violations(context):
    return ViolationService(context.application.bot_data["db"])


# ---------------------------------------------------------------------------
# Users: home, list, profile
# ---------------------------------------------------------------------------

@admin_only
async def users_home(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    counts = await _users(context).get_counts()
    open_reports = await _violations(context).count_open()
    await update.effective_message.reply_text(
        "👥 مدیریت کاربران\n\n"
        f"کل کاربران: {counts['total']}\n"
        f"مسدودشده: {counts['blocked']}\n"
        f"گزارش‌های باز: {open_reports}",
        reply_markup=users_home_keyboard(),
    )


@admin_only
async def users_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    page = int(parts[2])
    list_filter = parts[3]

    service = _users(context)
    rows, total = await service.list_users(
        page=page, blocked_only=(list_filter == "blocked")
    )
    if not rows:
        await update.effective_message.reply_text(
            "📭 کاربری برای نمایش نیست.", reply_markup=users_home_keyboard()
        )
        return

    total_pages = max(1, (total + service.PAGE_SIZE - 1) // service.PAGE_SIZE)
    title = "🚫 کاربران مسدودشده" if list_filter == "blocked" else "📄 آخرین کاربران"
    await update.effective_message.reply_text(
        f"{title}\nکل: {total} | صفحه {page + 1} از {total_pages}",
        reply_markup=users_list_keyboard(
            rows, page, total, service.PAGE_SIZE, list_filter
        ),
    )


async def _show_user(update, context, user_id):
    profile = await _users(context).get_profile(user_id)
    if not profile:
        await update.effective_message.reply_text("⚠️ کاربر پیدا نشد.")
        return

    username = f"@{profile['username']}" if profile["username"] else "—"
    lines = [
        f"👤 {profile['artistic_name'] or '—'}",
        f"🆔 {profile['telegram_id']} | {username}",
        f"نام: {profile['full_name'] or '—'} | سن: {profile['age'] or '—'}",
        f"ایمیل: {profile['email'] or '—'}",
        f"عضویت: {format_dt_both(profile['created_at'])}",
        "",
        f"📷 آثار: {profile['submissions']} | 🏁 ثبت‌نام فعال: {profile['registrations']}",
        f"🚨 گزارش‌های باز: {profile['open_reports']}",
        "",
    ]
    if profile["is_blocked"]:
        lines.append("وضعیت: 🚫 مسدود")
        lines.append(f"دلیل: {_clip(profile['blocked_reason'], 200)}")
        if profile["blocked_at"]:
            lines.append(f"از: {format_dt_both(profile['blocked_at'])}")
    else:
        lines.append("وضعیت: ✅ فعال")

    await update.effective_message.reply_text(
        "\n".join(lines),
        reply_markup=user_profile_keyboard(user_id, profile["is_blocked"]),
    )


@admin_only
async def user_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _show_user(update, context, int(query.data.split(":")[2]))


# ---------------------------------------------------------------------------
# Unblock (simple confirm, no conversation)
# ---------------------------------------------------------------------------

@admin_only
async def ask_unblock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = int(query.data.split(":")[2])
    await update.effective_message.reply_text(
        f"آیا مسدودسازی کاربر {user_id} لغو شود؟\n"
        "(آثاری که قبلاً حذف شده‌اند برنمی‌گردند.)",
        reply_markup=confirm_keyboard(f"admin:unbok:{user_id}", f"admin:u:{user_id}"),
    )


@admin_only
async def confirm_unblock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = int(query.data.split(":")[2])
    try:
        await _users(context).unblock_user(user_id, update.effective_user.id)
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Unblock failed")
        await update.effective_message.reply_text("❌ لغو مسدودسازی با مشکل مواجه شد.")
        return

    invalidate_block_cache(user_id)
    try:
        await context.bot.send_message(
            chat_id=user_id, text="✅ دسترسی شما به ربات بازگردانی شد."
        )
    except Exception:
        logger.info("Could not notify unblocked user %s", user_id)

    await update.effective_message.reply_text("✅ مسدودسازی لغو شد.")
    await _show_user(update, context, user_id)


# ---------------------------------------------------------------------------
# Search conversation
# ---------------------------------------------------------------------------

@admin_only
async def start_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data[STATE_KEY] = {}
    await update.effective_message.reply_text(
        "🔍 نام هنری، نام، نام کاربری، ایمیل یا شناسه عددی کاربر را بفرستید:",
        reply_markup=user_abort_keyboard(),
    )
    return SEARCH_TERM


@admin_only
async def receive_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = await _users(context).search_users(update.message.text or "")
    if not rows:
        await update.message.reply_text(
            "📭 نتیجه‌ای پیدا نشد. عبارت دیگری بفرستید یا انصراف دهید.",
            reply_markup=user_abort_keyboard(),
        )
        return SEARCH_TERM

    context.user_data.pop(STATE_KEY, None)
    await update.message.reply_text(
        f"🔍 {len(rows)} نتیجه:", reply_markup=users_results_keyboard(rows)
    )
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Block conversation
# ---------------------------------------------------------------------------

@admin_only
async def start_block(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = int(query.data.split(":")[2])

    profile = await _users(context).get_profile(user_id)
    if not profile:
        await update.effective_message.reply_text("⚠️ کاربر پیدا نشد.")
        return ConversationHandler.END
    if user_id in Config.ADMIN_IDS:
        await update.effective_message.reply_text("⚠️ مسدودسازی مدیران ممکن نیست.")
        return ConversationHandler.END
    if profile["is_blocked"]:
        await update.effective_message.reply_text("⚠️ این کاربر قبلاً مسدود شده است.")
        return ConversationHandler.END

    context.user_data[STATE_KEY] = {"target": user_id}
    await update.effective_message.reply_text(
        f"🚫 مسدودسازی {profile['artistic_name'] or user_id}\n\n"
        "دلیل را بنویسید (۳ تا ۳۰۰ کاراکتر):",
        reply_markup=user_abort_keyboard(),
    )
    return BLOCK_REASON


@admin_only
async def receive_block_reason(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get(STATE_KEY)
    if not state or "target" not in state:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END

    reason = (update.message.text or "").strip()
    if not 3 <= len(reason) <= 300:
        await update.message.reply_text("❌ دلیل باید بین ۳ تا ۳۰۰ کاراکتر باشد.")
        return BLOCK_REASON

    state["reason"] = reason
    await update.message.reply_text(
        f"دلیل: {reason}\n\nکدام اقدام انجام شود؟",
        reply_markup=block_confirm_keyboard(),
    )
    return BLOCK_CONFIRM


@admin_only
async def confirm_block(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    state = context.user_data.get(STATE_KEY)
    if not state or "reason" not in state:
        await update.effective_message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END

    user_id = state["target"]
    reason = state["reason"]
    disqualify = query.data.endswith(":1")

    try:
        disqualified = await _users(context).block_user(
            user_id, reason, update.effective_user.id, disqualify=disqualify
        )
    except ValueError as error:
        context.user_data.pop(STATE_KEY, None)
        await update.effective_message.reply_text(f"⚠️ {error}")
        return ConversationHandler.END
    except Exception:
        logger.exception("Block failed")
        context.user_data.pop(STATE_KEY, None)
        await update.effective_message.reply_text("❌ مسدودسازی با مشکل مواجه شد.")
        return ConversationHandler.END

    context.user_data.pop(STATE_KEY, None)
    invalidate_block_cache(user_id)

    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=(
                "⛔ دسترسی شما به ربات محدود شد.\n"
                f"دلیل: {reason}\n"
                "در صورت اعتراض با مدیر در ارتباط باشید."
            ),
        )
    except Exception:
        logger.info("Could not notify blocked user %s", user_id)

    text = "✅ کاربر مسدود شد."
    if disqualify:
        text += f"\n🗑 آثار حذف‌شده از مسابقه‌های باز: {disqualified}"
        if disqualified:
            text += "\n(اگر اثر برتر بوده، رتبه‌ها پاک شد؛ دوباره رتبه‌بندی کنید.)"
    await update.effective_message.reply_text(text)
    await _show_user(update, context, user_id)
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Manual violation report
# ---------------------------------------------------------------------------

@admin_only
async def start_manual_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = int(query.data.split(":")[2])

    if not await _users(context).get_profile(user_id):
        await update.effective_message.reply_text("⚠️ کاربر پیدا نشد.")
        return ConversationHandler.END

    context.user_data[STATE_KEY] = {"target": user_id}
    await update.effective_message.reply_text(
        "🚨 شرح تخلف را بنویسید (۵ تا ۱۰۰۰ کاراکتر):",
        reply_markup=user_abort_keyboard(),
    )
    return REPORT_TEXT


@admin_only
async def receive_manual_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get(STATE_KEY)
    if not state or "target" not in state:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END

    try:
        report_id = await _violations(context).create_manual(
            state["target"], update.message.text or "", update.effective_user.id
        )
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}")
        return REPORT_TEXT
    except Exception:
        logger.exception("Manual report failed")
        context.user_data.pop(STATE_KEY, None)
        await update.message.reply_text("❌ ثبت گزارش با مشکل مواجه شد.")
        return ConversationHandler.END

    user_id = state["target"]
    context.user_data.pop(STATE_KEY, None)
    await update.message.reply_text(f"✅ گزارش #{report_id} ثبت شد.")
    await _show_user(update, context, user_id)
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Reports: list and detail
# ---------------------------------------------------------------------------

@admin_only
async def reports_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    status = parts[2]
    page = int(parts[3])

    service = _violations(context)
    rows, total = await service.list_reports(status=status, page=page)
    label = REPORT_STATUS_LABELS.get(status, status)
    if not rows:
        await update.effective_message.reply_text(
            f"📭 گزارشی با وضعیت «{label}» نیست.",
            reply_markup=reports_list_keyboard([], 0, 0, service.PAGE_SIZE, status),
        )
        return

    total_pages = max(1, (total + service.PAGE_SIZE - 1) // service.PAGE_SIZE)
    await update.effective_message.reply_text(
        f"🚨 گزارش‌های تخلف — {label}\nکل: {total} | صفحه {page + 1} از {total_pages}",
        reply_markup=reports_list_keyboard(
            rows, page, total, service.PAGE_SIZE, status
        ),
    )


@admin_only
async def user_reports(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = int(query.data.split(":")[2])
    rows = await _violations(context).list_for_user(user_id)
    if not rows:
        await update.effective_message.reply_text("📭 گزارشی برای این کاربر ثبت نشده است.")
        return
    await update.effective_message.reply_text(
        f"📜 گزارش‌های کاربر {user_id}:",
        reply_markup=user_reports_keyboard(rows, user_id),
    )


async def _show_report(update, context, report_id):
    report = await _violations(context).get_report(report_id)
    if not report:
        await update.effective_message.reply_text("⚠️ گزارش پیدا نشد.")
        return

    message = update.effective_message
    if report["file_id"]:
        try:
            await message.reply_photo(
                photo=report["file_id"], caption="📤 عکس ارسال‌شده توسط کاربر"
            )
        except Exception:
            logger.exception("Could not send reported photo")
    if report["related_file_id"]:
        try:
            await message.reply_photo(
                photo=report["related_file_id"],
                caption=f"🖼 اثر مشابه (کد {report['related_submission_id']})",
            )
        except Exception:
            logger.exception("Could not send related photo")

    username = f"@{report['username']}" if report["username"] else "—"
    lines = [
        f"🚨 گزارش #{report['id']} — {REPORT_STATUS_LABELS.get(report['status'], report['status'])}",
        f"منبع: {SOURCE_LABELS.get(report['source'], report['source'])}",
        f"نوع: {KIND_LABELS.get(report['kind'], report['kind'])}",
        f"👤 {report['artistic_name'] or '—'} ({report['user_id']}) {username}",
    ]
    if report["contest_title"]:
        lines.append(f"🏆 مسابقه: {report['contest_title']}")
    if report["occurrences"] > 1:
        lines.append(f"🔁 تعداد تکرار: {report['occurrences']}")
    lines.append(f"🕒 {format_dt_both(report['created_at'])}")
    if report["details"]:
        lines += ["", f"📝 {_clip(report['details'], 800)}"]
    if report["resolution"]:
        lines += ["", f"✔️ تصمیم: {_clip(report['resolution'], 300)}"]

    await message.reply_text(
        "\n".join(lines),
        reply_markup=report_detail_keyboard(
            report_id, report["user_id"], report["status"] == "open"
        ),
    )


@admin_only
async def report_detail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _show_report(update, context, int(query.data.split(":")[2]))


# ---------------------------------------------------------------------------
# Resolve report conversation
# ---------------------------------------------------------------------------

@admin_only
async def start_resolve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    report_id = int(parts[2])
    new_status = "actioned" if parts[3] == "a" else "dismissed"

    report = await _violations(context).get_report(report_id)
    if not report or report["status"] != "open":
        await update.effective_message.reply_text(
            "⚠️ گزارش پیدا نشد یا قبلاً بررسی شده است."
        )
        return ConversationHandler.END

    context.user_data[STATE_KEY] = {"report_id": report_id, "new_status": new_status}
    action = "اقدام انجام‌شده" if new_status == "actioned" else "دلیل رد گزارش"
    await update.effective_message.reply_text(
        f"📝 {action} را بنویسید (۳ تا ۵۰۰ کاراکتر):",
        reply_markup=user_abort_keyboard(),
    )
    return RESOLVE_NOTE


@admin_only
async def receive_resolution(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get(STATE_KEY)
    if not state or "report_id" not in state:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END

    try:
        await _violations(context).resolve(
            state["report_id"],
            state["new_status"],
            update.message.text or "",
            update.effective_user.id,
        )
    except ValueError as error:
        message = str(error)
        if "قبلاً" in message or "پیدا نشد" in message:
            context.user_data.pop(STATE_KEY, None)
            await update.message.reply_text(f"⚠️ {message}")
            return ConversationHandler.END
        await update.message.reply_text(f"❌ {message}")
        return RESOLVE_NOTE
    except Exception:
        logger.exception("Resolve failed")
        context.user_data.pop(STATE_KEY, None)
        await update.message.reply_text("❌ ثبت تصمیم با مشکل مواجه شد.")
        return ConversationHandler.END

    report_id = state["report_id"]
    context.user_data.pop(STATE_KEY, None)
    await update.message.reply_text("✅ تصمیم ثبت شد.")
    await _show_report(update, context, report_id)
    return ConversationHandler.END


@admin_only
async def abort_user_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop(STATE_KEY, None)
    await update.effective_message.reply_text("❌ عملیات لغو شد.")
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register_admin_user_handlers(application):
    text_filter = filters.TEXT & ~filters.COMMAND

    conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(start_search, pattern=r"^admin:usearch$"),
            CallbackQueryHandler(start_block, pattern=r"^admin:blk:\d+$"),
            CallbackQueryHandler(start_manual_report, pattern=r"^admin:vrep:\d+$"),
            CallbackQueryHandler(start_resolve, pattern=r"^admin:rres:\d+:[ad]$"),
        ],
        states={
            SEARCH_TERM: [MessageHandler(text_filter, receive_search)],
            BLOCK_REASON: [MessageHandler(text_filter, receive_block_reason)],
            BLOCK_CONFIRM: [CallbackQueryHandler(confirm_block, pattern=r"^admin:blkok:[01]$")],
            REPORT_TEXT: [MessageHandler(text_filter, receive_manual_report)],
            RESOLVE_NOTE: [MessageHandler(text_filter, receive_resolution)],
        },
        fallbacks=[
            CommandHandler("cancel", abort_user_flow),
            CallbackQueryHandler(abort_user_flow, pattern=r"^admin:uabort$"),
        ],
        allow_reentry=True,
        per_chat=True,
        per_user=True,
    )

    application.add_handler(conversation)
    application.add_handler(CallbackQueryHandler(users_home, pattern=r"^admin:users$"))
    application.add_handler(CallbackQueryHandler(users_list, pattern=r"^admin:ulist:\d+:(all|blocked)$"))
    application.add_handler(CallbackQueryHandler(user_profile, pattern=r"^admin:u:\d+$"))
    application.add_handler(CallbackQueryHandler(ask_unblock, pattern=r"^admin:unb:\d+$"))
    application.add_handler(CallbackQueryHandler(confirm_unblock, pattern=r"^admin:unbok:\d+$"))
    application.add_handler(CallbackQueryHandler(reports_list, pattern=r"^admin:reps:(open|dismissed|actioned):\d+$"))
    application.add_handler(CallbackQueryHandler(user_reports, pattern=r"^admin:ureps:\d+$"))
    application.add_handler(CallbackQueryHandler(report_detail, pattern=r"^admin:rep:\d+$"))