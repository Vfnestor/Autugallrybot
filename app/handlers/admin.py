import functools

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
from app.keyboards.admin import (
    FIELD_LABELS,
    STATUS_LABELS,
    abort_keyboard,
    admin_menu,
    confirm_create_keyboard,
    confirm_status_keyboard,
    contest_detail_keyboard,
    contests_list_keyboard,
    edit_fields_keyboard,
)
from app.services.audit_service import AuditService
from app.services.contest_admin_service import (
    NULLABLE_FIELDS,
    TIME_FIELDS,
    ContestAdminService,
)
from app.services.contest_service import ContestService
from app.services.judging.base import ProviderConfigError
from app.services.judging_service import JudgingService
from app.utils import format_dt_both, parse_datetime


(
    TITLE,
    THEME,
    DESCRIPTION,
    RULES,
    STARTS_AT,
    CLOSE_AT,
    JUDGING_AT,
    RESULTS_AT,
    CONFIRM,
    EDIT_VALUE,
) = range(10)


TEXT_LIMITS = {
    "title": (3, 255),
    "theme": (3, 500),
    "description": (1, 2000),
    "rules": (1, 3000),
}

RUN_STATUS_LABELS = {
    "running": "🔄 در حال اجرا",
    "completed": "✅ کامل",
    "partial": "⚠️ ناقص",
    "interrupted": "⛔ قطع‌شده",
    "failed": "❌ ناموفق",
}

DATE_HINT = (
    "فرمت: سال/ماه/روز ساعت:دقیقه\n"
    "شمسی: 1405/09/20 18:00\n"
    "میلادی: 2026-12-11 18:00\n"
    f"ساعت بر اساس منطقه زمانی {Config.TIMEZONE_NAME} است."
)


def parse_input_datetime(text):
    try:
        return parse_datetime(text)
    except ValueError as error:
        raise ValueError(f"{error}\n\n{DATE_HINT}")


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _input_text(update):
    return (update.message.text or "").strip()


async def _log_denied(update, context):
    user = update.effective_user
    if update.callback_query:
        payload = update.callback_query.data
    elif update.effective_message:
        payload = update.effective_message.text
    else:
        payload = None
    try:
        await AuditService(context.application.bot_data["db"]).log(
            user.id,
            "admin.access_denied",
            details={"input": (payload or "")[:100]},
        )
    except Exception:
        logger.exception("Could not write access-denied audit entry")


def admin_only(func):
    """Server-side access control: private chat + Telegram ID in ADMIN_IDS."""

    @functools.wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        chat = update.effective_chat
        query = update.callback_query

        if not user or not chat or chat.type != "private":
            if query:
                await query.answer()
            return ConversationHandler.END

        if user.id not in Config.ADMIN_IDS:
            await _log_denied(update, context)
            if query:
                await query.answer("⛔ شما دسترسی مدیریتی ندارید.", show_alert=True)
            return ConversationHandler.END

        return await func(update, context, *args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# Menu and listing
# ---------------------------------------------------------------------------

@admin_only
async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "🛠 پنل مدیریت", reply_markup=admin_menu()
    )


@admin_only
async def show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await update.effective_message.reply_text(
        "🛠 پنل مدیریت", reply_markup=admin_menu()
    )


@admin_only
async def list_contests(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    service = ContestService(context.application.bot_data["db"])
    contests = await service.list_contests(limit=10)
    if not contests:
        await update.effective_message.reply_text(
            "📭 هنوز مسابقه‌ای ساخته نشده است.", reply_markup=admin_menu()
        )
        return
    await update.effective_message.reply_text(
        "📋 آخرین مسابقات:", reply_markup=contests_list_keyboard(contests)
    )


async def _show_contest(update, context, contest_id):
    service = ContestService(context.application.bot_data["db"])
    contest = await service.get_contest_by_id(contest_id)
    if not contest:
        await update.effective_message.reply_text(
            "⚠️ مسابقه پیدا نشد.", reply_markup=admin_menu()
        )
        return

    stats = await service.get_contest_stats(contest_id)
    allowed = sorted(service.allowed_transitions(contest["status"]))
    can_edit = bool(ContestAdminService.editable_fields(contest["status"]))

    text = (
        f"🏆 {contest['title']}\n"
        f"🆔 شناسه: {contest['id']}\n"
        f"📌 وضعیت: {STATUS_LABELS.get(contest['status'], contest['status'])}\n\n"
        f"🎯 موضوع: {contest['theme']}\n\n"
        f"🕒 شروع: {format_dt_both(contest['starts_at'])}\n"
        f"⏳ پایان مهلت ارسال: {format_dt_both(contest['submissions_close_at'])}\n"
        f"⚖️ داوری: {format_dt_both(contest['judging_at']) if contest['judging_at'] else 'تعیین نشده'}\n"
        f"📣 اعلام نتایج: {format_dt_both(contest['results_at']) if contest['results_at'] else 'تعیین نشده'}\n\n"
        f"👥 ثبت‌نام‌شده‌ها: {stats['registrations']}\n"
        f"📷 آثار ثبت‌شده: {stats['submissions']}"
    )
    await update.effective_message.reply_text(
        text,
        reply_markup=contest_detail_keyboard(
            contest_id, allowed, can_edit, contest["status"]
        ),
    )


@admin_only
async def view_contest(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])
    await _show_contest(update, context, contest_id)


# ---------------------------------------------------------------------------
# Status change
# ---------------------------------------------------------------------------

@admin_only
async def ask_status_change(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    contest_id = int(parts[2])
    new_status = parts[3]
    if new_status not in STATUS_LABELS:
        await update.effective_message.reply_text("⚠️ وضعیت نامعتبر است.")
        return
    await update.effective_message.reply_text(
        f"آیا وضعیت مسابقه {contest_id} به «{STATUS_LABELS[new_status]}» تغییر کند؟",
        reply_markup=confirm_status_keyboard(contest_id, new_status),
    )


@admin_only
async def confirm_status_change(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    contest_id = int(parts[2])
    new_status = parts[3]
    service = ContestService(context.application.bot_data["db"])
    try:
        await service.update_contest_status(
            contest_id, new_status, actor_id=update.effective_user.id
        )
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Contest status change failed")
        await update.effective_message.reply_text("❌ تغییر وضعیت با مشکل مواجه شد.")
        return
    await update.effective_message.reply_text("✅ وضعیت مسابقه تغییر کرد.")
    await _show_contest(update, context, contest_id)


# ---------------------------------------------------------------------------
# AI judging
# ---------------------------------------------------------------------------

@admin_only
async def run_judging(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])

    service = JudgingService(context.application.bot_data["db"], context.bot)
    try:
        run_id, total = await service.start_run(
            contest_id, actor_id=update.effective_user.id
        )
    except ProviderConfigError as error:
        await update.effective_message.reply_text(
            f"⚠️ تنظیمات هوش مصنوعی کامل نیست:\n{error}"
        )
        return
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Could not start judging run")
        await update.effective_message.reply_text("❌ شروع داوری با مشکل مواجه شد.")
        return

    # Runs in the background so the bot keeps answering other updates.
    context.application.create_task(
        service.run(run_id, contest_id, notify_chat_id=update.effective_chat.id),
        update=update,
    )
    await update.effective_message.reply_text(
        f"⚖️ داوری شروع شد ({total} اثر).\n"
        "پس از پایان برایتان پیام می‌فرستم. پیشرفت را با «وضعیت داوری» ببینید."
    )


@admin_only
async def judging_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])

    service = JudgingService(context.application.bot_data["db"], context.bot)
    counts, last_run = await service.get_status(contest_id)

    lines = [
        f"📊 وضعیت داوری مسابقه {contest_id}",
        "",
        f"✅ داوری‌شده: {counts['done']}",
        f"⏳ در انتظار: {counts['pending']}",
        f"🔄 در حال پردازش: {counts['processing']}",
        f"❌ ناموفق: {counts['failed']}",
    ]
    if last_run:
        lines += [
            "",
            f"آخرین اجرا: {RUN_STATUS_LABELS.get(last_run['status'], last_run['status'])}",
            f"شروع: {format_dt_both(last_run['started_at'])}",
            f"موفق/ناموفق: {last_run['succeeded']} / {last_run['failed']}",
        ]
        if last_run["note"]:
            lines.append(f"توضیح: {_clip(last_run['note'], 200)}")
    await update.effective_message.reply_text("\n".join(lines))


# ---------------------------------------------------------------------------
# Contest editing
# ---------------------------------------------------------------------------

@admin_only
async def edit_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])
    contest = await ContestService(
        context.application.bot_data["db"]
    ).get_contest_by_id(contest_id)
    if not contest:
        await update.effective_message.reply_text(
            "⚠️ مسابقه پیدا نشد.", reply_markup=admin_menu()
        )
        return
    fields = ContestAdminService.editable_fields(contest["status"])
    if not fields:
        await update.effective_message.reply_text(
            "⚠️ این مسابقه دیگر قابل ویرایش نیست."
        )
        return
    await update.effective_message.reply_text(
        "✏️ کدام بخش ویرایش شود؟",
        reply_markup=edit_fields_keyboard(contest_id, fields),
    )


def _current_value_text(contest, field):
    value = contest[field]
    if field in TIME_FIELDS:
        return format_dt_both(value) if value else "تعیین نشده"
    return _clip(value, 300) if value else "ندارد"


@admin_only
async def start_edit_field(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    contest_id = int(parts[2])
    field = parts[3]

    contest = await ContestService(
        context.application.bot_data["db"]
    ).get_contest_by_id(contest_id)
    if not contest:
        await update.effective_message.reply_text(
            "⚠️ مسابقه پیدا نشد.", reply_markup=admin_menu()
        )
        return ConversationHandler.END

    if field not in ContestAdminService.editable_fields(contest["status"]):
        await update.effective_message.reply_text(
            "⚠️ در وضعیت فعلی مسابقه، این بخش قابل ویرایش نیست."
        )
        return ConversationHandler.END

    context.user_data["edit_field"] = {"contest_id": contest_id, "field": field}

    text = (
        f"✏️ ویرایش «{FIELD_LABELS[field]}»\n\n"
        f"مقدار فعلی:\n{_current_value_text(contest, field)}\n\n"
        "مقدار جدید را وارد کنید:"
    )
    if field in TIME_FIELDS:
        text += "\n\n" + DATE_HINT
    if field in NULLABLE_FIELDS:
        text += "\n\nبرای پاک کردن مقدار، علامت - بفرستید."

    await update.effective_message.reply_text(text, reply_markup=abort_keyboard())
    return EDIT_VALUE


@admin_only
async def receive_edit_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get("edit_field")
    if not state:
        await update.message.reply_text(
            "⚠️ اطلاعات ویرایش منقضی شده است. دوباره شروع کنید.",
            reply_markup=admin_menu(),
        )
        return ConversationHandler.END

    contest_id = state["contest_id"]
    field = state["field"]
    text = _input_text(update)

    if field in NULLABLE_FIELDS and text == "-":
        value = None
    elif field in TIME_FIELDS:
        try:
            value = parse_input_datetime(text)
        except ValueError as error:
            await update.message.reply_text(f"❌ {error}")
            return EDIT_VALUE
    else:
        low, high = TEXT_LIMITS[field]
        if not low <= len(text) <= high:
            await update.message.reply_text(
                f"❌ طول متن باید بین {low} تا {high} کاراکتر باشد."
            )
            return EDIT_VALUE
        value = text

    service = ContestAdminService(context.application.bot_data["db"])
    try:
        await service.update_field(
            contest_id, field, value, actor_id=update.effective_user.id
        )
    except ValueError as error:
        await update.message.reply_text(f"⚠️ {error}")
        return EDIT_VALUE
    except Exception:
        logger.exception("Contest edit failed")
        context.user_data.pop("edit_field", None)
        await update.message.reply_text(
            "❌ ذخیره تغییر با مشکل مواجه شد.", reply_markup=admin_menu()
        )
        return ConversationHandler.END

    context.user_data.pop("edit_field", None)
    await update.message.reply_text("✅ تغییر ذخیره شد.")
    await _show_contest(update, context, contest_id)
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Contest creation conversation
# ---------------------------------------------------------------------------

@admin_only
async def start_create(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data["new_contest"] = {}
    await update.effective_message.reply_text(
        "➕ ساخت مسابقه جدید\n\n🏆 عنوان مسابقه را وارد کنید:",
        reply_markup=abort_keyboard(),
    )
    return TITLE


@admin_only
async def receive_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = _input_text(update)
    if not 3 <= len(value) <= 255:
        await update.message.reply_text("❌ عنوان باید بین ۳ تا ۲۵۵ کاراکتر باشد.")
        return TITLE
    context.user_data["new_contest"]["title"] = value
    await update.message.reply_text(
        "🎯 موضوع هفته را وارد کنید:", reply_markup=abort_keyboard()
    )
    return THEME


@admin_only
async def receive_theme(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = _input_text(update)
    if not 3 <= len(value) <= 500:
        await update.message.reply_text("❌ موضوع باید بین ۳ تا ۵۰۰ کاراکتر باشد.")
        return THEME
    context.user_data["new_contest"]["theme"] = value
    await update.message.reply_text(
        "📝 توضیحات مسابقه را وارد کنید (برای رد کردن، علامت - بفرستید):",
        reply_markup=abort_keyboard(),
    )
    return DESCRIPTION


@admin_only
async def receive_description(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = _input_text(update)
    if value == "-":
        value = None
    elif len(value) > 2000:
        await update.message.reply_text("❌ توضیحات نباید بیش از ۲۰۰۰ کاراکتر باشد.")
        return DESCRIPTION
    context.user_data["new_contest"]["description"] = value
    await update.message.reply_text(
        "📜 قوانین مسابقه را وارد کنید (برای رد کردن، علامت - بفرستید):",
        reply_markup=abort_keyboard(),
    )
    return RULES


@admin_only
async def receive_rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = _input_text(update)
    if value == "-":
        value = None
    elif len(value) > 3000:
        await update.message.reply_text("❌ قوانین نباید بیش از ۳۰۰۰ کاراکتر باشد.")
        return RULES
    context.user_data["new_contest"]["rules"] = value
    await update.message.reply_text(
        "🕒 زمان شروع مسابقه را وارد کنید:\n\n" + DATE_HINT,
        reply_markup=abort_keyboard(),
    )
    return STARTS_AT


@admin_only
async def receive_starts_at(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        value = parse_input_datetime(_input_text(update))
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}")
        return STARTS_AT
    context.user_data["new_contest"]["starts_at"] = value
    await update.message.reply_text(
        "⏳ پایان مهلت ارسال آثار را وارد کنید:\n\n" + DATE_HINT,
        reply_markup=abort_keyboard(),
    )
    return CLOSE_AT


@admin_only
async def receive_close_at(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data["new_contest"]
    try:
        value = parse_input_datetime(_input_text(update))
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}")
        return CLOSE_AT
    if value <= data["starts_at"]:
        await update.message.reply_text("❌ پایان مهلت باید بعد از زمان شروع باشد.")
        return CLOSE_AT
    data["submissions_close_at"] = value
    await update.message.reply_text(
        "⚖️ زمان داوری را وارد کنید (برای رد کردن، علامت - بفرستید):\n\n" + DATE_HINT,
        reply_markup=abort_keyboard(),
    )
    return JUDGING_AT


@admin_only
async def receive_judging_at(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data["new_contest"]
    text = _input_text(update)
    if text == "-":
        value = None
    else:
        try:
            value = parse_input_datetime(text)
        except ValueError as error:
            await update.message.reply_text(f"❌ {error}")
            return JUDGING_AT
        if value < data["submissions_close_at"]:
            await update.message.reply_text(
                "❌ زمان داوری باید بعد از پایان مهلت ارسال باشد."
            )
            return JUDGING_AT
    data["judging_at"] = value
    await update.message.reply_text(
        "📣 زمان اعلام نتایج را وارد کنید (برای رد کردن، علامت - بفرستید):\n\n" + DATE_HINT,
        reply_markup=abort_keyboard(),
    )
    return RESULTS_AT


def _summary(data):
    def fmt(value):
        return format_dt_both(value) if value else "تعیین نشده"

    return (
        "📋 خلاصه مسابقه:\n\n"
        f"🏆 عنوان: {data['title']}\n"
        f"🎯 موضوع: {data['theme']}\n"
        f"📝 توضیحات: {data['description'] or 'ندارد'}\n"
        f"📜 قوانین: {data['rules'] or 'ندارد'}\n\n"
        f"🕒 شروع: {fmt(data['starts_at'])}\n"
        f"⏳ پایان مهلت: {fmt(data['submissions_close_at'])}\n"
        f"⚖️ داوری: {fmt(data['judging_at'])}\n"
        f"📣 اعلام نتایج: {fmt(data['results_at'])}\n\n"
        "اگر زمان شروع گذشته باشد مسابقه «فعال» می‌شود، "
        "در غیر این صورت «زمان‌بندی‌شده» ثبت می‌شود."
    )


@admin_only
async def receive_results_at(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data["new_contest"]
    text = _input_text(update)
    if text == "-":
        value = None
    else:
        try:
            value = parse_input_datetime(text)
        except ValueError as error:
            await update.message.reply_text(f"❌ {error}")
            return RESULTS_AT
        floor = data["judging_at"] or data["submissions_close_at"]
        if value < floor:
            await update.message.reply_text(
                "❌ زمان اعلام نتایج باید بعد از زمان داوری باشد."
            )
            return RESULTS_AT
    data["results_at"] = value
    await update.message.reply_text(
        _summary(data), reply_markup=confirm_create_keyboard()
    )
    return CONFIRM


@admin_only
async def confirm_create(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    data = context.user_data.get("new_contest")
    if not data or "results_at" not in data:
        await update.effective_message.reply_text(
            "⚠️ اطلاعات مسابقه منقضی شده است. دوباره شروع کنید.",
            reply_markup=admin_menu(),
        )
        return ConversationHandler.END

    service = ContestService(context.application.bot_data["db"])
    try:
        contest = await service.create_contest(
            title=data["title"],
            theme=data["theme"],
            description=data["description"],
            rules=data["rules"],
            starts_at=data["starts_at"],
            submissions_close_at=data["submissions_close_at"],
            judging_at=data["judging_at"],
            results_at=data["results_at"],
            actor_id=update.effective_user.id,
        )
    except ValueError as error:
        context.user_data.pop("new_contest", None)
        await update.effective_message.reply_text(
            f"⚠️ {error}", reply_markup=admin_menu()
        )
        return ConversationHandler.END
    except Exception:
        logger.exception("Contest creation failed")
        context.user_data.pop("new_contest", None)
        await update.effective_message.reply_text(
            "❌ ساخت مسابقه با مشکل مواجه شد.", reply_markup=admin_menu()
        )
        return ConversationHandler.END

    context.user_data.pop("new_contest", None)
    await update.effective_message.reply_text("✅ مسابقه ثبت شد.")
    await _show_contest(update, context, contest["id"])
    return ConversationHandler.END


@admin_only
async def abort_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop("new_contest", None)
    context.user_data.pop("edit_field", None)
    await update.effective_message.reply_text(
        "❌ عملیات لغو شد.", reply_markup=admin_menu()
    )
    return ConversationHandler.END


def register_admin_handlers(application):
    text_filter = filters.TEXT & ~filters.COMMAND

    conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(start_create, pattern=r"^admin:new$"),
            CallbackQueryHandler(start_edit_field, pattern=r"^admin:ef:\d+:[a-z_]+$"),
        ],
        states={
            TITLE: [MessageHandler(text_filter, receive_title)],
            THEME: [MessageHandler(text_filter, receive_theme)],
            DESCRIPTION: [MessageHandler(text_filter, receive_description)],
            RULES: [MessageHandler(text_filter, receive_rules)],
            STARTS_AT: [MessageHandler(text_filter, receive_starts_at)],
            CLOSE_AT: [MessageHandler(text_filter, receive_close_at)],
            JUDGING_AT: [MessageHandler(text_filter, receive_judging_at)],
            RESULTS_AT: [MessageHandler(text_filter, receive_results_at)],
            CONFIRM: [
                CallbackQueryHandler(confirm_create, pattern=r"^admin:create$")
            ],
            EDIT_VALUE: [MessageHandler(text_filter, receive_edit_value)],
        },
        fallbacks=[
            CommandHandler("cancel", abort_flow),
            CallbackQueryHandler(abort_flow, pattern=r"^admin:abort$"),
        ],
        allow_reentry=True,
        per_chat=True,
        per_user=True,
    )

    application.add_handler(conversation)
    application.add_handler(CommandHandler("admin", admin_command))
    application.add_handler(CallbackQueryHandler(show_menu, pattern=r"^admin:menu$"))
    application.add_handler(CallbackQueryHandler(list_contests, pattern=r"^admin:list$"))
    application.add_handler(CallbackQueryHandler(view_contest, pattern=r"^admin:view:\d+$"))
    application.add_handler(CallbackQueryHandler(edit_menu, pattern=r"^admin:edit:\d+$"))
    application.add_handler(CallbackQueryHandler(run_judging, pattern=r"^admin:jrun:\d+$"))
    application.add_handler(CallbackQueryHandler(judging_status, pattern=r"^admin:jstat:\d+$"))
    application.add_handler(
        CallbackQueryHandler(ask_status_change, pattern=r"^admin:set:\d+:[a-z]+$")
    )
    application.add_handler(
        CallbackQueryHandler(confirm_status_change, pattern=r"^admin:ok:\d+:[a-z]+$")
    )