import math

from telegram import InputMediaPhoto, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from app.config import logger
from app.keyboards.gallery import (
    archive_contest_keyboard,
    archive_gallery_keyboard,
    archive_list_keyboard,
    hall_keyboard,
)
from app.services.awards_service import AwardsService
from app.services.gallery_service import GalleryService
from app.utils import format_jalali


MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def _pages(total, size):
    return max(1, math.ceil(total / size))


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _date(value):
    return format_jalali(value, "%Y/%m/%d")


async def _prepare(update: Update):
    """Answer the callback and allow private chats only."""
    query = update.callback_query
    await query.answer()
    if update.effective_chat.type != "private":
        await query.message.reply_text(
            "برای مشاهده این بخش به گفت‌وگوی خصوصی ربات مراجعه کنید."
        )
        return None
    return query


async def _send_photos(message, items, build_caption):
    """Send photos as one album; fall back to single photos on any error."""
    captions = [build_caption(item)[:1024] for item in items]

    if len(items) >= 2:
        try:
            media = [
                InputMediaPhoto(media=item["file_id"], caption=caption)
                for item, caption in zip(items, captions)
            ]
            await message.reply_media_group(media=media)
            return
        except Exception:
            logger.exception("Album failed; sending photos one by one")

    for item, caption in zip(items, captions):
        try:
            await message.reply_photo(photo=item["file_id"], caption=caption)
        except Exception:
            logger.exception("Could not send gallery photo")


# ---------------------------------------------------------------------------
# Contest archive
# ---------------------------------------------------------------------------

async def archive_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = await _prepare(update)
    if query is None:
        return

    page = int(query.data.split(":")[2]) if query.data.startswith("arc:list:") else 0

    service = GalleryService(context.application.bot_data["db"])
    rows, total = await service.list_archive(page)
    pages = _pages(total, service.ARCHIVE_PAGE_SIZE)

    if not rows and total:
        page = pages - 1
        rows, total = await service.list_archive(page)

    if not rows:
        await query.message.reply_text("📭 هنوز مسابقه‌ای در آرشیو نیست.")
        return

    items = [
        (row["id"], f"🏁 {_clip(row['title'], 26)} • {_date(row['starts_at'])}")
        for row in rows
    ]
    await query.message.reply_text(
        f"📚 آرشیو مسابقات\nکل: {total} | صفحه {page + 1} از {pages}",
        reply_markup=archive_list_keyboard(items, page, pages),
    )


async def archive_contest(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = await _prepare(update)
    if query is None:
        return

    contest_id = int(query.data.split(":")[2])
    data = await GalleryService(context.application.bot_data["db"]).get_archive_contest(
        contest_id
    )
    if not data:
        await query.message.reply_text("⚠️ این مسابقه در آرشیو موجود نیست.")
        return

    contest = data["contest"]
    stats = data["stats"]

    lines = [
        f"🏁 {contest['title']}",
        f"📅 {_date(contest['starts_at'])}",
        f"🎯 موضوع: {contest['theme']}",
    ]
    if contest["description"]:
        lines.append(f"📝 {_clip(contest['description'], 400)}")
    lines += [
        "",
        f"👥 شرکت‌کننده: {stats['participants']} | 📷 آثار: {stats['submissions']} "
        f"| 🎯 آثار برتر: {stats['finalists']}",
    ]
    if data["podium"]:
        lines += ["", "🏆 سکوی برندگان:"]
        for row in data["podium"]:
            medal = MEDALS.get(row["final_rank"], "🏅")
            score = row["final_score"] if row["final_score"] is not None else "—"
            lines.append(f"{medal} {row['artistic_name'] or '—'} — {score}")

    await query.message.reply_text(
        "\n".join(lines),
        reply_markup=archive_contest_keyboard(contest_id, bool(stats["finalists"])),
    )


async def archive_gallery(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = await _prepare(update)
    if query is None:
        return

    parts = query.data.split(":")
    contest_id = int(parts[2])
    page = int(parts[3])

    service = GalleryService(context.application.bot_data["db"])
    items, total = await service.list_contest_finalists(contest_id, page)
    pages = _pages(total, service.PHOTO_PAGE_SIZE)

    if not items:
        await query.message.reply_text(
            "📭 اثری برای نمایش وجود ندارد.",
            reply_markup=archive_gallery_keyboard(contest_id, 0, 1),
        )
        return

    def caption(item):
        rank = item["final_rank"]
        marker = MEDALS.get(rank, "🏅")
        score = item["final_score"] if item["final_score"] is not None else "—"
        return f"{marker} رتبه {rank}\n👤 {item['artistic_name'] or '—'}\n⭐ {score}"

    await _send_photos(query.message, items, caption)
    await query.message.reply_text(
        f"🖼 آثار برتر — صفحه {page + 1} از {pages}",
        reply_markup=archive_gallery_keyboard(contest_id, page, pages),
    )


# ---------------------------------------------------------------------------
# Hall of fame
# ---------------------------------------------------------------------------

async def hall_of_fame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = await _prepare(update)
    if query is None:
        return

    view, page = "w", 0
    if query.data.startswith("hof:"):
        _, view, raw_page = query.data.split(":")
        page = int(raw_page)

    db = context.application.bot_data["db"]
    service = GalleryService(db)
    if view == "t":
        items, total = await service.list_top_scores(page)
        heading = "امتیازهای برتر همه‌زمان"
    else:
        items, total = await service.list_winners(page)
        heading = "برندگان مسابقات"
    pages = _pages(total, service.PHOTO_PAGE_SIZE)

    if not items:
        await query.message.reply_text(
            "🖼 گالری افتخارات\n\nهنوز اثری در این بخش نیست.",
            reply_markup=hall_keyboard(view, 0, 1),
        )
        return

    titles = await AwardsService(db).get_titles([item["user_id"] for item in items])

    def caption(item):
        score = item["final_score"] if item["final_score"] is not None else "—"
        name = item["artistic_name"] or "—"
        if view == "t":
            marker = MEDALS.get(item["final_rank"], "🏅")
            text = (
                f"⭐ {score} — {name}\n🏁 {item['contest_title']}\n"
                f"{marker} رتبه {item['final_rank']}"
            )
        else:
            text = f"🥇 {item['contest_title']}\n👤 {name}\n⭐ {score}"
        user_titles = titles.get(item["user_id"])
        if user_titles:
            text += "\n" + " | ".join(user_titles)
        return text

    await _send_photos(query.message, items, caption)
    await query.message.reply_text(
        f"🏆 گالری افتخارات — {heading}\nصفحه {page + 1} از {pages}",
        reply_markup=hall_keyboard(view, page, pages),
    )


def register_gallery_handlers(application):
    # Must be registered before the generic "menu:" handler in start.py.
    application.add_handler(CallbackQueryHandler(archive_list, pattern=r"^menu:archive$"))
    application.add_handler(CallbackQueryHandler(archive_list, pattern=r"^arc:list:\d+$"))
    application.add_handler(CallbackQueryHandler(archive_contest, pattern=r"^arc:c:\d+$"))
    application.add_handler(CallbackQueryHandler(archive_gallery, pattern=r"^arc:w:\d+:\d+$"))
    application.add_handler(CallbackQueryHandler(hall_of_fame, pattern=r"^menu:gallery$"))
    application.add_handler(CallbackQueryHandler(hall_of_fame, pattern=r"^hof:(w|t):\d+$"))