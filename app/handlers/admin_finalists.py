import json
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

from app.config import logger
from app.handlers.admin import admin_only
from app.keyboards.admin import (
    adjust_abort_keyboard,
    confirm_keyboard,
    finalist_detail_keyboard,
    finalists_keyboard,
)
from app.services.finalist_service import FinalistService, IncompleteJudgingError
from app.services.judging.scoring import CRITERIA
from app.services.results_publisher import ResultsPublisher
from app.utils import format_dt_both


ADJ_SCORE, ADJ_REASON = range(2)

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _json(value):
    if value is None:
        return {}
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return {}
    return value


def parse_score(text):
    cleaned = text.strip().translate(_DIGITS)
    for separator in ("٫", ",", "،"):
        cleaned = cleaned.replace(separator, ".")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError("امتیاز باید یک عدد باشد.")
    if not value.is_finite() or not Decimal(0) <= value <= Decimal(100):
        raise ValueError("امتیاز باید بین ۰ تا ۱۰۰ باشد.")
    return value.quantize(Decimal("0.01"))


def _service(context):
    return FinalistService(context.application.bot_data["db"])


# ---------------------------------------------------------------------------
# Selection and listing
# ---------------------------------------------------------------------------

async def _do_select(update, context, contest_id, force):
    try:
        info = await _service(context).select_finalists(
            contest_id,
            update.effective_user.id,
            allow_incomplete=force,
        )
    except IncompleteJudgingError as error:
        await update.effective_message.reply_text(
            f"⚠️ {error}\n\n"
            "می‌توانید ابتدا «اجرای داوری / ادامه» را بزنید، یا بدون این آثار ادامه دهید "
            "(این آثار از رقابت کنار می‌روند).",
            reply_markup=confirm_keyboard(
                f"admin:finf:{contest_id}", f"admin:view:{contest_id}"
            ),
        )
        return
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Finalist selection failed")
        await update.effective_message.reply_text("❌ انتخاب آثار برتر با مشکل مواجه شد.")
        return

    await _show_finalists(update, context, contest_id, header=f"🎯 {info['selected']} اثر برتر انتخاب شد.")


@admin_only
async def select_finalists_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _do_select(update, context, int(query.data.split(":")[2]), force=False)


@admin_only
async def select_finalists_forced_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _do_select(update, context, int(query.data.split(":")[2]), force=True)


async def _show_finalists(update, context, contest_id, header=None):
    rows = await _service(context).list_finalists(contest_id)
    if not rows:
        await update.effective_message.reply_text(
            "📭 هنوز آثار برتر انتخاب نشده است. ابتدا «🎯 انتخاب آثار برتر» را بزنید."
        )
        return

    lines = []
    if header:
        lines += [header, ""]
    lines += [f"🏅 آثار برتر مسابقه {contest_id} ({len(rows)} اثر)", ""]
    for position, row in enumerate(rows, 1):
        rank_text = f" | رتبه {row['final_rank']}" if row["final_rank"] else ""
        lines.append(
            f"{position}. {row['artistic_name']} — ⭐ {row['final_score']} "
            f"(AI {row['ai_score']}){rank_text} [کد {row['id']}]"
        )
    lines += ["", "برای دیدن جزئیات یا اصلاح امتیاز، روی اثر بزنید."]
    await update.effective_message.reply_text(
        "\n".join(lines), reply_markup=finalists_keyboard(rows, contest_id)
    )


@admin_only
async def show_finalists_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await _show_finalists(update, context, int(query.data.split(":")[2]))


@admin_only
async def show_submission_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    submission_id = int(query.data.split(":")[2])

    service = _service(context)
    detail = await service.get_submission_detail(submission_id)
    if not detail or detail["status"] != "submitted":
        await update.effective_message.reply_text("⚠️ اثر پیدا نشد.")
        return

    rank = detail["final_rank"] if detail["final_rank"] else "—"
    caption = (
        f"🆔 اثر {detail['id']} | 👤 {detail['artistic_name']}\n"
        f"🤖 امتیاز AI: {detail['ai_score']}\n"
        f"⭐ امتیاز نهایی: {detail['final_score']}\n"
        f"🥇 رتبه: {rank}"
    )
    try:
        await update.effective_message.reply_photo(
            photo=detail["file_id"], caption=caption
        )
    except Exception:
        logger.exception("Could not send submission photo")

    criteria = _json(detail["ai_criteria_scores"])
    feedback = _json(detail["ai_feedback"])

    lines = ["📋 امتیاز معیارها:"]
    for criterion in CRITERIA:
        lines.append(f"• {criterion.label}: {criteria.get(criterion.key, '—')}")
    if feedback.get("strengths"):
        lines += ["", "✅ نقاط قوت:"] + [f"• {item}" for item in feedback["strengths"]]
    if feedback.get("weaknesses"):
        lines += ["", "⚠️ نقاط ضعف:"] + [f"• {item}" for item in feedback["weaknesses"]]
    if feedback.get("summary"):
        lines += ["", f"📝 خلاصه: {feedback['summary']}"]
    lines += ["", f"🧠 مدل: {detail['model_version'] or '—'}"]

    adjustments = await service.list_adjustments(submission_id)
    if adjustments:
        lines += ["", "🛠 اصلاح‌های اخیر:"]
        for item in adjustments:
            lines.append(
                f"• {item['old_score']} ← {item['new_score']} | {_clip(item['reason'], 120)} "
                f"({format_dt_both(item['created_at'])})"
            )

    can_adjust = bool(
        detail["is_finalist"] and detail["contest_status"] == "judging"
    )
    await update.effective_message.reply_text(
        _clip("\n".join(lines), 4000),
        reply_markup=finalist_detail_keyboard(
            submission_id, detail["contest_id"], can_adjust
        ),
    )


# ---------------------------------------------------------------------------
# Score adjustment conversation
# ---------------------------------------------------------------------------

@admin_only
async def start_adjust(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    submission_id = int(query.data.split(":")[2])

    detail = await _service(context).get_submission_detail(submission_id)
    if (
        not detail
        or detail["status"] != "submitted"
        or not detail["is_finalist"]
        or detail["contest_status"] != "judging"
    ):
        await update.effective_message.reply_text(
            "⚠️ امتیاز این اثر در حال حاضر قابل اصلاح نیست."
        )
        return ConversationHandler.END

    context.user_data["adjust"] = {"submission_id": submission_id}
    await update.effective_message.reply_text(
        f"✏️ اصلاح امتیاز اثر {submission_id} ({detail['artistic_name']})\n"
        f"امتیاز فعلی: {detail['final_score']}\n\n"
        "امتیاز جدید را وارد کنید (۰ تا ۱۰۰، اعشار مجاز):",
        reply_markup=adjust_abort_keyboard(),
    )
    return ADJ_SCORE


@admin_only
async def receive_adjust_score(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get("adjust")
    if not state:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END
    try:
        value = parse_score(update.message.text or "")
    except ValueError as error:
        await update.message.reply_text(f"❌ {error}")
        return ADJ_SCORE
    state["new_score"] = value
    await update.message.reply_text(
        "📝 دلیل تغییر امتیاز را بنویسید (حداقل ۵ کاراکتر):",
        reply_markup=adjust_abort_keyboard(),
    )
    return ADJ_REASON


@admin_only
async def receive_adjust_reason(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get("adjust")
    if not state or "new_score" not in state:
        await update.message.reply_text("⚠️ اطلاعات منقضی شده است. دوباره شروع کنید.")
        return ConversationHandler.END

    reason = (update.message.text or "").strip()
    if not 5 <= len(reason) <= 500:
        await update.message.reply_text("❌ دلیل باید بین ۵ تا ۵۰۰ کاراکتر باشد.")
        return ADJ_REASON

    submission_id = state["submission_id"]
    try:
        old, new, cleared = await _service(context).adjust_score(
            submission_id, state["new_score"], reason, update.effective_user.id
        )
    except ValueError as error:
        context.user_data.pop("adjust", None)
        await update.message.reply_text(f"⚠️ {error}")
        return ConversationHandler.END
    except Exception:
        logger.exception("Score adjustment failed")
        context.user_data.pop("adjust", None)
        await update.message.reply_text("❌ اصلاح امتیاز با مشکل مواجه شد.")
        return ConversationHandler.END

    context.user_data.pop("adjust", None)
    text = f"✅ امتیاز اثر {submission_id} از {old} به {new} تغییر کرد."
    if cleared:
        text += "\n⚠️ رتبه‌های قبلی پاک شد؛ دوباره «تعیین رتبه نهایی» را بزنید."
    await update.message.reply_text(
        text,
        reply_markup=finalist_detail_keyboard(submission_id, 0, False)
        if False
        else None,
    )
    return ConversationHandler.END


@admin_only
async def abort_adjust(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop("adjust", None)
    await update.effective_message.reply_text("❌ اصلاح امتیاز لغو شد.")
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------

@admin_only
async def ask_ranks_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])

    rows = await _service(context).list_finalists(contest_id)
    if not rows:
        await update.effective_message.reply_text(
            "⚠️ ابتدا آثار برتر را انتخاب کنید."
        )
        return

    lines = [
        "🔢 رتبه‌بندی پیشنهادی (بر اساس امتیاز نهایی؛ در تساوی، اثر زودتر ثبت‌شده بالاتر):",
        "",
    ]
    for position, row in enumerate(rows, 1):
        lines.append(f"{position}. {row['artistic_name']} — {row['final_score']} [کد {row['id']}]")
    lines += ["", "رتبه‌ها ثبت شوند؟"]
    await update.effective_message.reply_text(
        "\n".join(lines),
        reply_markup=confirm_keyboard(
            f"admin:rankok:{contest_id}", f"admin:view:{contest_id}"
        ),
    )


@admin_only
async def confirm_ranks_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])
    try:
        count = await _service(context).assign_ranks(
            contest_id, update.effective_user.id
        )
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Ranking failed")
        await update.effective_message.reply_text("❌ تعیین رتبه با مشکل مواجه شد.")
        return
    await _show_finalists(
        update, context, contest_id, header=f"✅ رتبه‌ی {count} اثر ثبت شد."
    )


# ---------------------------------------------------------------------------
# Publication
# ---------------------------------------------------------------------------

@admin_only
async def ask_publish_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])
    await update.effective_message.reply_text(
        f"📣 انتشار نتایج مسابقه {contest_id}\n\n"
        "پس از انتشار:\n"
        "• مسابقه «پایان‌یافته» می‌شود و امتیازها دیگر قابل اصلاح نیستند.\n"
        "• نتایج به گروه (در صورت تنظیم) و به همه شرکت‌کنندگان ارسال می‌شود.\n"
        "• این کار قابل بازگشت نیست.\n\nادامه می‌دهید؟",
        reply_markup=confirm_keyboard(
            f"admin:pubok:{contest_id}", f"admin:view:{contest_id}"
        ),
    )


async def _announce_and_report(bot, chat_id, contest, participants):
    try:
        stats = await ResultsPublisher(bot).announce(contest, participants)
        group_text = "ارسال شد" if stats["group"] else "ارسال نشد یا تنظیم نشده"
        text = (
            "📣 گزارش اعلان نتایج:\n"
            f"• گروه: {group_text}\n"
            f"• پیام خصوصی: {stats['sent']} موفق، {stats['failed']} ناموفق"
        )
    except Exception:
        logger.exception("Result announcement failed")
        text = "❌ ارسال اعلان‌ها با خطا مواجه شد (نتایج در دیتابیس ثبت شده است)."
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        logger.exception("Could not send announcement report")


@admin_only
async def confirm_publish_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    contest_id = int(query.data.split(":")[2])
    try:
        contest, participants = await _service(context).publish_results(
            contest_id, update.effective_user.id
        )
    except ValueError as error:
        await update.effective_message.reply_text(f"⚠️ {error}")
        return
    except Exception:
        logger.exception("Publishing results failed")
        await update.effective_message.reply_text("❌ انتشار نتایج با مشکل مواجه شد.")
        return

    context.application.create_task(
        _announce_and_report(
            context.bot, update.effective_chat.id, contest, participants
        ),
        update=update,
    )
    await update.effective_message.reply_text(
        "✅ نتایج ثبت شد و مسابقه «پایان‌یافته» است.\n"
        "ارسال اعلان‌ها در حال انجام است؛ گزارش آن را می‌فرستم."
    )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register_admin_finalist_handlers(application):
    text_filter = filters.TEXT & ~filters.COMMAND

    adjust_conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(start_adjust, pattern=r"^admin:adj:\d+$")
        ],
        states={
            ADJ_SCORE: [MessageHandler(text_filter, receive_adjust_score)],
            ADJ_REASON: [MessageHandler(text_filter, receive_adjust_reason)],
        },
        fallbacks=[
            CommandHandler("cancel", abort_adjust),
            CallbackQueryHandler(abort_adjust, pattern=r"^admin:adjabort$"),
        ],
        allow_reentry=True,
        per_chat=True,
        per_user=True,
    )

    application.add_handler(adjust_conversation)
    application.add_handler(CallbackQueryHandler(select_finalists_cb, pattern=r"^admin:fin:\d+$"))
    application.add_handler(CallbackQueryHandler(select_finalists_forced_cb, pattern=r"^admin:finf:\d+$"))
    application.add_handler(CallbackQueryHandler(show_finalists_cb, pattern=r"^admin:top:\d+$"))
    application.add_handler(CallbackQueryHandler(show_submission_cb, pattern=r"^admin:sub:\d+$"))
    application.add_handler(CallbackQueryHandler(ask_ranks_cb, pattern=r"^admin:rank:\d+$"))
    application.add_handler(CallbackQueryHandler(confirm_ranks_cb, pattern=r"^admin:rankok:\d+$"))
    application.add_handler(CallbackQueryHandler(ask_publish_cb, pattern=r"^admin:pub:\d+$"))
    application.add_handler(CallbackQueryHandler(confirm_publish_cb, pattern=r"^admin:pubok:\d+$"))