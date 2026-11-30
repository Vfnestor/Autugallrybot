from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, CallbackQueryHandler, filters

from app.config import Config, logger
from app.keyboards.contest import submission_actions, archive_navigation
from app.services.contest_service import ContestService
from app.services.image_service import ImageService
from app.services.profile_service import ProfileService
from app.utils import format_dt


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _archive_caption(item):
    """Telegram captions are limited to 1024 characters, so fields are clipped."""
    lines = [
        f"🏆 مسابقه: {_clip(item['contest_title'], 100)}",
        f"🎯 موضوع: {_clip(item['contest_theme'], 200)}",
    ]

    # Scores and notes are shown only after the results are published.
    if item["contest_status"] == "completed":
        ai_score = item["ai_score"] if item["ai_score"] is not None else "ثبت نشده"
        final_score = item["final_score"] if item["final_score"] is not None else "ثبت نشده"
        rank = item["final_rank"] if item["final_rank"] is not None else "ثبت نشده"
        lines.append(f"🤖 امتیاز هوش مصنوعی: {ai_score}")
        lines.append(f"⭐ امتیاز نهایی: {final_score}")
        lines.append(f"🥇 رتبه: {rank}")
        if item["judge_notes"]:
            lines.append(f"📝 توضیحات داوری: {_clip(item['judge_notes'], 400)}")
    else:
        lines.append("⏳ وضعیت: در انتظار داوری و اعلام نتایج")

    return "\n".join(lines)


async def receive_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    user = update.effective_user
    if not message or not user or update.effective_chat.type != "private":
        return

    db = context.application.bot_data["db"]
    if not await ProfileService(db).is_profile_complete(user.id):
        await message.reply_text("⚠️ ابتدا باید پروفایل خود را تکمیل کنید.")
        return

    service = ContestService(db)
    contest = await service.get_active_contest()
    if not contest:
        await message.reply_text("📭 در حال حاضر امکان ارسال عکس وجود ندارد.")
        return

    if not await service.is_registered(contest["id"], user.id):
        await message.reply_text(
            "⚠️ ابتدا از بخش «شرکت در مسابقه» وارد مسابقه شوید."
        )
        return

    count = await service.get_user_photo_count(contest["id"], user.id)
    if count["total"] >= Config.MAX_PHOTOS_PER_USER:
        await message.reply_text(
            f"⛔ شما سهمیه {Config.MAX_PHOTOS_PER_USER} عکس خود را استفاده کرده‌اید.\n\n"
            "برای ارسال عکس جدید، ابتدا یکی از آثار قبلی را حذف کنید."
        )
        return

    photo = message.photo[-1]
    try:
        ImageService.validate_size(photo.file_size)
        telegram_file = await context.bot.get_file(photo.file_id)
        image_bytes = bytes(await telegram_file.download_as_bytearray())
        image_data = ImageService.analyze_image(image_bytes)
        submission = await service.add_submission(
            contest_id=contest["id"],
            user_id=user.id,
            file_id=photo.file_id,
            file_unique_id=photo.file_unique_id,
            image_data=image_data,
        )
        updated_count = await service.get_user_photo_count(contest["id"], user.id)
        await message.reply_text(
            f"✅ عکس شما با موفقیت ثبت شد.\n\n"
            f"🆔 کد اثر: {submission['id']}\n\n"
            f"📷 تعداد آثار ثبت‌شده: {updated_count['total']} از {Config.MAX_PHOTOS_PER_USER}\n\n"
            f"🎯 موضوع: {contest['theme']}\n\nممنون از شرکت شما در مسابقه.",
            reply_markup=submission_actions(submission["id"]),
        )
        logger.info("Photo submitted: user=%s submission=%s", user.id, submission["id"])
    except ValueError as error:
        await message.reply_text(f"⚠️ {error}")
    except Exception:
        logger.exception("Photo submission failed")
        await message.reply_text("❌ دریافت و ثبت عکس با مشکل مواجه شد.\nلطفاً دوباره تلاش کنید.")


async def show_my_submissions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if update.effective_chat.type != "private":
        return
    service = ContestService(context.application.bot_data["db"])
    contest = await service.get_current_contest()
    if not contest:
        await query.message.reply_text("هنوز مسابقه‌ای برای نمایش وجود ندارد.")
        return
    submissions = await service.get_user_submissions(contest["id"], update.effective_user.id)
    if not submissions:
        await query.message.reply_text("📷 هنوز عکسی در مسابقه جاری ارسال نکرده‌اید.")
        return
    await query.message.reply_text(f"🖼 آثار شما در مسابقه {contest['title']}\nتعداد آثار: {len(submissions)}")
    for item in submissions:
        await query.message.reply_photo(
            photo=item["file_id"],
            caption=f"🆔 کد اثر: {item['id']}\n📅 تاریخ ارسال: {format_dt(item['created_at'])}",
            reply_markup=submission_actions(item["id"]),
        )


async def delete_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if update.effective_chat.type != "private":
        return
    try:
        submission_id = int(query.data.split(":")[2])
        service = ContestService(context.application.bot_data["db"])
        await service.delete_submission(submission_id, update.effective_user.id)
        await query.message.reply_text("🗑 عکس با موفقیت از آثار فعال مسابقه حذف شد.")
    except ValueError as error:
        await query.message.reply_text(f"⚠️ {error}")
    except Exception:
        logger.exception("Submission deletion failed")
        await query.message.reply_text("❌ حذف عکس با مشکل مواجه شد.")


async def show_archive(update: Update, context: ContextTypes.DEFAULT_TYPE, page=0):
    query = update.callback_query
    await query.answer()
    if update.effective_chat.type != "private":
        return
    page = max(0, page)
    service = ContestService(context.application.bot_data["db"])
    rows, total = await service.get_personal_archive(update.effective_user.id, page=page, page_size=5)
    if not rows:
        await query.message.reply_text("📚 آرشیو شخصی شما هنوز خالی است.")
        return
    total_pages = max(1, (total + 4) // 5)
    await query.message.reply_text(f"📚 آرشیو آثار شما\nصفحه {page + 1} از {total_pages}\nمجموع آثار: {total}")
    for item in rows:
        await query.message.reply_photo(
            photo=item["file_id"],
            caption=_archive_caption(item),
        )
    await query.message.reply_text(
        "برای مرور صفحات آرشیو:",
        reply_markup=archive_navigation(page, total_pages),
    )


async def archive_first_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_archive(update, context, page=0)


async def archive_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try:
        page = int(query.data.split(":")[2])
    except (ValueError, IndexError):
        await query.answer("شماره صفحه معتبر نیست.", show_alert=True)
        return
    await show_archive(update, context, page)


def register_submission_handlers(application):
    application.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.PHOTO, receive_photo))
    application.add_handler(CallbackQueryHandler(show_my_submissions, pattern=r"^contest:my$"))
    application.add_handler(CallbackQueryHandler(delete_submission, pattern=r"^contest:delete:\d+$"))
    application.add_handler(CallbackQueryHandler(archive_first_page, pattern=r"^contest:archive$"))
    application.add_handler(CallbackQueryHandler(archive_first_page, pattern=r"^menu:my_photos$"))
    application.add_handler(CallbackQueryHandler(archive_callback, pattern=r"^contest:archive:\d+$"))