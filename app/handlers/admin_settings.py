from decimal import Decimal, InvalidOperation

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
from app.handlers.admin import admin_only
from app.keyboards.admin import confirm_keyboard
from app.keyboards.admin_settings import (
    chat_keyboard,
    contest_stats_keyboard,
    settings_abort_keyboard,
    settings_menu_keyboard,
    stats_keyboard,
    weights_keyboard,
)
from app.services.contest_service import ContestService
from app.services.judging.scoring import CRITERIA, CRITERIA_KEYS
from app.services.settings_service import SettingsService
from app.services.stats_service import StatsService


WEIGHT_VALUE, CHAT_OPEN, CHAT_CLOSE = range(3)

STATE_KEY = "sadmin"

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
LABELS = {criterion.key: criterion.label for criterion in CRITERIA}

STATUS_NAMES = (
    ("active", "فعال"),
    ("scheduled", "زمان‌بندی‌شده"),
    ("judging", "در حال داوری"),
    ("completed", "پایان‌یافته"),
    ("cancelled", "لغوشده"),
)


def _normalize(text):
    cleaned = (text or "").strip().translate(_DIGITS)
    for separator in ("٫", ",", "،"):
        cleaned = cleaned.replace(separator, ".")
    return cleaned


def parse_weight(text):
    try:
        value = Decimal(_normalize(text))
    except InvalidOperation:
        raise ValueError("وزن باید یک عدد باشد.")
    if not value.is_finite() or not Decimal(0) <= value <= Decimal(100):
        raise ValueError("وزن باید بین ۰ تا ۱۰۰ باشد.")
    return float(value)


def parse_hour(text):
    cleaned = _normalize(text)
    if not cleaned.isdigit():
        raise ValueError("ساعت باید یک عدد صحیح باشد.")
    return int(cleaned)


def _service(context):
    return SettingsService(context.application.bot_data["db"])


def _fmt(value):
    return f"{value:g}"


# ---------------------------------------------------------------------------
# Settings menu
# ---------------------------------------------------------------------------

@admin_only
async def settings_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await update.effective_message.reply_text(
        "⚙️ تنظیمات", reply_markup=settings_menu_keyboard()
    )


# ---------------------------------------------------------------------------
# Judging weights
# ---------------------------------------------------------------------------

async def _show_weights(update, context, header=None):
    weights, custom = await _service(context).get_weights()
    total = sum(weights.values())

    lines = []
    if header:
        lines += [header, ""]
    lines += [
        f"⚖️ وزن معیارهای داوری ({'سفارشی' if custom else 'پیش‌فرض'})",
        f"جمع وزن‌ها: {_fmt(total)}",
        "",
    ]
    for criterion in CRITERIA:
        weight = weights[criterion.key]
        lines.append(
            f"• {criterion.label}: {_fmt(weight)} ({weight / total * 100:.1f}٪)"
        )
    lines += [
        "",
        "وزن‌ها نسبی‌اند و خودکار نرمال می‌شوند. تغییر فقط روی داوری‌های بعدی اثر دارد "
        "و تا زمانی که مسابقه‌ای در حال داوری است ممکن نیست.",
    ]

    await update.effective_message.reply_text(
        "\n".join(lines),
        reply_markup=weights_keyboard(
            [
                (criterion.key, criterion.label, _fmt(weights[criterion.key]))
                for criterion in CRITERIA
            ]
        ),
    )


@admin_only
async def show_weights(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await _show_weights(update, context)


@admin_only
async def start_weight_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    key = query.data.split(":")[2]
    if key not in CRITERIA_KEYS:
        await update.effective_message.reply_text("⚠️ معیار نامعتبر است.")
        return ConversationHandler.END

    service = _service(context)
    try:
        await service.assert_weights_editable()
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return ConversationHandler.END

    weights, _ = await service.get_weights()
    context.user_data[STATE_KEY] = {"criterion": key}
    await update.effective_message.reply_text(
        f"✏️ وزن «{LABELS[key]}»\nمقدار فعلی: {_fmt(weights[key])}\n\n"
        "وزن جدید را وارد کنید (عدد ۰ تا ۱۰۰، اعشار مجاز):",
        reply_markup=settings_abort_keyboard(),
    )
    return WEIGHT_VALUE


@admin_only
async def receive_weight_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get(STATE_KEY)
    if not state or "criterion" not in state:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END

    try:
        value = parse_weight(update.message.text)
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}")
        return WEIGHT_VALUE

    key = state["criterion"]
    try:
        await _service(context).set_weight(key, value, update.effective_user.id)
    except ValueError as error:
        context.user_data.pop(STATE_KEY, None)
        await update.message.reply_text(f"⚠️ {error}")
        return ConversationHandler.END
    except Exception:
        logger.exception("Weight update failed")
        context.user_data.pop(STATE_KEY, None)
        await update.message.reply_text("❌ ذخیره وزن با مشکل مواجه شد.")
        return ConversationHandler.END

    context.user_data.pop(STATE_KEY, None)
    await _show_weights(update, context, header=f"✅ وزن «{LABELS[key]}» ذخیره شد.")
    return ConversationHandler.END


@admin_only
async def ask_weights_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await update.effective_message.reply_text(
        "همه وزن‌ها به مقدار پیش‌فرض برگردند؟",
        reply_markup=confirm_keyboard("admin:wresetok", "admin:weights"),
    )


@admin_only
async def confirm_weights_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    try:
        await _service(context).reset_weights(update.effective_user.id)
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Weights reset failed")
        await update.effective_message.reply_text("❌ بازنشانی با مشکل مواجه شد.")
        return
    await _show_weights(update, context, header="✅ وزن‌ها به پیش‌فرض برگشتند.")


# ---------------------------------------------------------------------------
# Chat hours
# ---------------------------------------------------------------------------

async def _show_chat(update, context, header=None):
    hours = await _service(context).get_chat_hours()
    lines = []
    if header:
        lines += [header, ""]
    lines += [
        "🕒 ساعات چت گروه",
        "",
        f"شنبه تا پنجشنبه: {hours['open']:02d}:00 تا {hours['close']:02d}:00",
        "جمعه: تمام روز آزاد",
        f"منبع: {'تنظیم‌شده از پنل' if hours['custom'] else 'پیش‌فرض (متغیرهای محیطی)'}",
        f"منطقه زمانی: {Config.TIMEZONE_NAME}",
    ]
    if hours["open"] > hours["close"]:
        lines.append("بازه شبانه است (تا بامداد روز بعد ادامه دارد).")
    if Config.CHAT_GROUP_ID is None:
        lines += ["", "⚠️ CHAT_GROUP_ID تنظیم نشده؛ مدیریت گروه غیرفعال است."]
    lines += ["", "تغییر تا حداکثر ۱ دقیقه بعد اعمال می‌شود."]
    await update.effective_message.reply_text(
        "\n".join(lines), reply_markup=chat_keyboard()
    )


@admin_only
async def show_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await _show_chat(update, context)


@admin_only
async def start_chat_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data[STATE_KEY] = {}
    await update.effective_message.reply_text(
        "🕒 ساعت شروع چت را وارد کنید (عدد ۰ تا ۲۳):",
        reply_markup=settings_abort_keyboard(),
    )
    return CHAT_OPEN


@admin_only
async def receive_chat_open(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get(STATE_KEY)
    if state is None:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END
    try:
        hour = parse_hour(update.message.text)
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}")
        return CHAT_OPEN
    if not 0 <= hour <= 23:
        await update.message.reply_text("❌ ساعت شروع باید بین ۰ تا ۲۳ باشد.")
        return CHAT_OPEN

    state["open"] = hour
    await update.message.reply_text(
        "🕒 ساعت پایان چت را وارد کنید (عدد ۱ تا ۲۴؛ ۲۴ یعنی نیمه‌شب):",
        reply_markup=settings_abort_keyboard(),
    )
    return CHAT_CLOSE


@admin_only
async def receive_chat_close(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get(STATE_KEY)
    if not state or "open" not in state:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END
    try:
        hour = parse_hour(update.message.text)
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}")
        return CHAT_CLOSE
    if not 1 <= hour <= 24:
        await update.message.reply_text("❌ ساعت پایان باید بین ۱ تا ۲۴ باشد.")
        return CHAT_CLOSE
    if hour == state["open"]:
        await update.message.reply_text("❌ ساعت پایان نباید با ساعت شروع یکی باشد.")
        return CHAT_CLOSE

    try:
        await _service(context).set_chat_hours(
            state["open"], hour, update.effective_user.id
        )
    except ValueError as error:
        context.user_data.pop(STATE_KEY, None)
        await update.message.reply_text(f"⚠️ {error}")
        return ConversationHandler.END
    except Exception:
        logger.exception("Chat hours update failed")
        context.user_data.pop(STATE_KEY, None)
        await update.message.reply_text("❌ ذخیره ساعات با مشکل مواجه شد.")
        return ConversationHandler.END

    context.user_data.pop(STATE_KEY, None)
    await _show_chat(update, context, header="✅ ساعات چت ذخیره شد.")
    return ConversationHandler.END


@admin_only
async def ask_chat_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await update.effective_message.reply_text(
        "ساعات چت به مقدار پیش‌فرض (متغیرهای محیطی) برگردد؟",
        reply_markup=confirm_keyboard("admin:chresetok", "admin:chat"),
    )


@admin_only
async def confirm_chat_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    try:
        await _service(context).reset_chat_hours(update.effective_user.id)
    except Exception:
        logger.exception("Chat hours reset failed")
        await update.effective_message.reply_text("❌ بازنشانی با مشکل مواجه شد.")
        return
    await _show_chat(update, context, header="✅ ساعات چت به پیش‌فرض برگشت.")


@admin_only
async def abort_settings_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop(STATE_KEY, None)
    await update.effective_message.reply_text("❌ عملیات لغو شد.")
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

@admin_only
async def stats_overview(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    db = context.application.bot_data["db"]
    data = await StatsService(db).overview()

    users = data["users"]
    subs = data["submissions"]
    judging = data["judging"]
    reports = data["reports"]
    contests = data["contests"]

    contest_line = " | ".join(
        f"{name}: {contests.get(key, 0)}" for key, name in STATUS_NAMES
    )

    text = (
        "📈 آمار کلی\n\n"
        f"👥 کاربران: {users['total']} (جدید ۷ روز: {users['week']} | ۳۰ روز: {users['month']})\n"
        f"✅ پروفایل کامل: {users['complete']} | 🚫 مسدود: {users['blocked']}\n\n"
        f"🏆 مسابقات: {data['contests_total']}\n{contest_line}\n\n"
        f"📷 آثار: {subs['total']} (۷ روز اخیر: {subs['week']})\n"
        f"🙋 شرکت‌کننده یکتا: {subs['participants']} | رد صلاحیت: {subs['disqualified']}\n\n"
        f"⚖️ داوری: {judging['done']} موفق | {judging['failed']} ناموفق\n"
        f"🚨 گزارش‌های تخلف: {reports['open']} باز از {reports['total']}\n\n"
        "برای آمار هر مسابقه، یکی را انتخاب کنید:"
    )
    recent = await ContestService(db).list_contests(limit=5)
    await update.effective_message.reply_text(
        text, reply_markup=stats_keyboard(recent)
    )


def _bar(count, peak):
    if not count or not peak:
        return ""
    return "█" * max(1, round(count * 10 / peak))


def _num(value):
    return "—" if value is None else f"{float(value):.2f}"


@admin_only
async def contest_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])

    report = await StatsService(context.application.bot_data["db"]).contest_report(
        contest_id
    )
    if not report:
        await update.effective_message.reply_text("⚠️ مسابقه پیدا نشد.")
        return

    contest = report["contest"]
    buckets = [
        ("زیر ۶۰", report["b1"]),
        ("۶۰ تا ۶۹", report["b2"]),
        ("۷۰ تا ۷۹", report["b3"]),
        ("۸۰ تا ۸۹", report["b4"]),
        ("۹۰ تا ۱۰۰", report["b5"]),
    ]
    peak = max(count for _, count in buckets)

    lines = [
        f"📈 {contest['title']} (#{contest['id']})",
        "",
        f"🏁 ثبت‌نام فعال: {report['registrations']}",
        f"🙋 شرکت‌کننده یکتا: {report['participants']}",
        f"📷 آثار: {report['submissions']} (معتبر: {report['valid']} | رد صلاحیت: {report['disqualified']})",
        f"⚖️ داوری‌شده: {report['judged']} | ناموفق: {report['failed']}",
        f"🎯 آثار برتر: {report['finalists']}",
        f"🛠 اصلاح امتیاز: {report['adjustments']} | 🚨 گزارش تخلف: {report['reports']}",
        "",
        f"میانگین امتیاز AI: {_num(report['avg_score'])}",
        f"بیشینه: {_num(report['max_score'])} | کمینه: {_num(report['min_score'])}",
    ]
    if report["judged"]:
        lines += ["", "📊 توزیع امتیاز:"]
        for label, count in buckets:
            lines.append(f"{label}: {_bar(count, peak)} {count}")

    await update.effective_message.reply_text(
        "\n".join(lines), reply_markup=contest_stats_keyboard(contest_id)
    )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register_admin_settings_handlers(application):
    text_filter = filters.TEXT & ~filters.COMMAND

    conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(start_weight_edit, pattern=r"^admin:wedit:[a-z_]+$"),
            CallbackQueryHandler(start_chat_edit, pattern=r"^admin:chedit$"),
        ],
        states={
            WEIGHT_VALUE: [MessageHandler(text_filter, receive_weight_value)],
            CHAT_OPEN: [MessageHandler(text_filter, receive_chat_open)],
            CHAT_CLOSE: [MessageHandler(text_filter, receive_chat_close)],
        },
        fallbacks=[
            CommandHandler("cancel", abort_settings_flow),
            CallbackQueryHandler(abort_settings_flow, pattern=r"^admin:sabort$"),
        ],
        allow_reentry=True,
        per_chat=True,
        per_user=True,
    )

    application.add_handler(conversation)
    application.add_handler(CallbackQueryHandler(settings_menu, pattern=r"^admin:settings$"))
    application.add_handler(CallbackQueryHandler(show_weights, pattern=r"^admin:weights$"))
    application.add_handler(CallbackQueryHandler(ask_weights_reset, pattern=r"^admin:wreset$"))
    application.add_handler(CallbackQueryHandler(confirm_weights_reset, pattern=r"^admin:wresetok$"))
    application.add_handler(CallbackQueryHandler(show_chat, pattern=r"^admin:chat$"))
    application.add_handler(CallbackQueryHandler(ask_chat_reset, pattern=r"^admin:chreset$"))
    application.add_handler(CallbackQueryHandler(confirm_chat_reset, pattern=r"^admin:chresetok$"))
    application.add_handler(CallbackQueryHandler(stats_overview, pattern=r"^admin:stats$"))
    application.add_handler(CallbackQueryHandler(contest_stats, pattern=r"^admin:cstats:\d+$"))