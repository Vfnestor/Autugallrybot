
import logging

from telegram import Update
from telegram.ext import (
    ContextTypes,
    MessageHandler,
    CallbackQueryHandler,
    filters
)

from app.services.contest_service import ContestService
from app.services.image_service import ImageService
from app.services.profile_service import ProfileService

from app.keyboards.contest import (
    submission_actions,
    archive_navigation
)

logger = logging.getLogger(__name__)


async def receive_photo(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    message = update.effective_message
    user = update.effective_user

    if not message or not user:
        return

    if update.effective_chat.type != "private":
        return

    db = context.application.bot_data["db"]

    profile_service = ProfileService(db)

    if not await profile_service.is_profile_complete(user.id):

        await message.reply_text(
            "⚠️ ابتدا باید پروفایل خود را تکمیل کنید."
        )

        return

    service = ContestService(db)

    contest = await service.get_active_contest()

    if not contest:

        await message.reply_text(
            "📭 در حال حاضر امکان ارسال عکس وجود ندارد."
        )

        return

    count = await service.get_user_photo_count(
        contest["id"],
        user.id
    )

    if count["total"] >= 3:

        await message.reply_text(
            "⛔ شما هر سه سهمیه عکس خود را استفاده کرده‌اید.\n\n"
            "برای ارسال عکس جدید، ابتدا یکی از آثار قبلی را حذف کنید."
        )

        return

    photo = message.photo[-1]

    try:

        ImageService.validate_size(
            photo.file_size
        )

        telegram_file = await context.bot.get_file(
            photo.file_id
        )

        image_bytes = bytes(
            await telegram_file.download_as_bytearray()
        )

        image_data = ImageService.analyze_image(
            image_bytes
        )

        submission = await service.add_submission(
            contest_id=contest["id"],
            user_id=user.id,
            file_id=photo.file_id,
            file_unique_id=photo.file_unique_id,
            image_data=image_data
        )

        updated_count = await service.get_user_photo_count(
            contest["id"],
            user.id
        )

        await message.reply_text(
            f"""
✅ عکس شما با موفقیت ثبت شد.

🆔 کد اثر: {submission['id']}

📷 تعداد آثار ثبت‌شده:
{updated_count['total']} از ۳

🎯 موضوع:
{contest['theme']}

ممنون از شرکت شما در مسابقه.
""",
            reply_markup=submission_actions(
                submission["id"]
            )
        )

        logger.info(
            "Photo submitted: user=%s submission=%s",
            user.id,
            submission["id"]
        )

    except ValueError as error:

        await message.reply_text(
            f"⚠️ {error}"
        )

    except Exception:

        logger.exception(
            "Photo submission failed"
        )

        await message.reply_text(
            "❌ دریافت و ثبت عکس با مشکل مواجه شد.\n"
            "لطفاً دوباره تلاش کنید."
        )


async def show_my_submissions(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    if update.effective_chat.type != "private":
        return

    db = context.application.bot_data["db"]

    service = ContestService(db)

    contest = await service.get_current_contest()

    if not contest:

        await query.message.reply_text(
            "هنوز مسابقه‌ای برای نمایش وجود ندارد."
        )

        return

    submissions = await service.get_user_submissions(
        contest["id"],
        update.effective_user.id
    )

    if not submissions:

        await query.message.reply_text(
            "📷 هنوز عکسی در مسابقه جاری ارسال نکرده‌اید."
        )

        return

    await query.message.reply_text(
        f"🖼 آثار شما در مسابقه {contest['title']}\n"
        f"تعداد آثار: {len(submissions)}"
    )

    for item in submissions:

        await query.message.reply_photo(
            photo=item["file_id"],
            caption=(
                f"🆔 کد اثر: {item['id']}\n"
                f"📅 تاریخ ارسال: "
                f"{item['created_at'].strftime('%Y/%m/%d %H:%M')}"
            ),
            reply_markup=submission_actions(
                item["id"]
            )
        )


async def delete_submission(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    if update.effective_chat.type != "private":
        return

    try:

        submission_id = int(
            query.data.split(":")[2]
        )

        db = context.application.bot_data["db"]

        service = ContestService(db)

        await service.delete_submission(
            submission_id,
            update.effective_user.id
        )

        await query.message.reply_text(
            "🗑 عکس با موفقیت از آثار فعال مسابقه حذف شد."
        )

    except ValueError as error:

        await query.message.reply_text(
            f"⚠️ {error}"
        )

    except Exception:

        logger.exception(
            "Submission deletion failed"
        )

        await query.message.reply_text(
            "❌ حذف عکس با مشکل مواجه شد."
        )


async def show_archive(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    page=0
):

    query = update.callback_query

    await query.answer()

    if update.effective_chat.type != "private":
        return

    db = context.application.bot_data["db"]

    service = ContestService(db)

    rows, total = await service.get_personal_archive(
        update.effective_user.id,
        page=page,
        page_size=5
    )

    if not rows:

        await query.message.reply_text(
            "📚 آرشیو شخصی شما هنوز خالی است."
        )

        return

    total_pages = max(
        1,
        (total + 4) // 5
    )

    await query.message.reply_text(
        f"📚 آرشیو آثار شما\n"
        f"صفحه {page + 1} از {total_pages}\n"
        f"مجموع آثار: {total}"
    )

    for item in rows:

        score = (
            str(item["final_score"])
            if item["final_score"] is not None
            else "در انتظار داوری"
        )

        rank = (
            str(item["final_rank"])
            if item["final_rank"] is not None
            else "ثبت نشده"
        )

        await query.message.reply_photo(
            photo=item["file_id"],
            caption=(
                f"🏆 مسابقه: {item['contest_title']}\n"
                f"🎯 موضوع: {item['contest_theme']}\n"
                f"⭐ امتیاز نهایی: {score}\n"
                f"🥇 رتبه: {rank}"
            )
        )

    await query.message.reply_text(
        "برای مرور صفحات آرشیو:",
        reply_markup=archive_navigation(
            page,
            total_pages
        )
    )


async def archive_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    try:

        page = int(
            query.data.split(":")[2]
        )

        await show_archive(
            update,
            context,
            page
        )

    except (ValueError, IndexError):

        await query.answer(
            "شماره صفحه معتبر نیست.",
            show_alert=True
        )


def register_submission_handlers(application):

    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.PHOTO,
            receive_photo
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            show_my_submissions,
            pattern=r"^contest:my$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            delete_submission,
            pattern=r"^contest:delete:\d+$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            lambda update, context: show_archive(
                update,
                context,
                page=0
            ),
            pattern=r"^contest:archive$"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            archive_callback,
            pattern=r"^contest:archive:\d+$"
        )
    )
