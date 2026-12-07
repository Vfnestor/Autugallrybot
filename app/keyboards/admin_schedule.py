from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def jobs_keyboard(items, contest_id):
    """items: list of (job_id, button_text)."""
    rows = [
        [InlineKeyboardButton(text, callback_data=f"admin:job:{job_id}")]
        for job_id, text in items
    ]
    if contest_id:
        rows.append([
            InlineKeyboardButton("🔙 صفحه مسابقه", callback_data=f"admin:view:{contest_id}")
        ])
    rows.append([InlineKeyboardButton("🔙 منوی مدیریت", callback_data="admin:menu")])
    return InlineKeyboardMarkup(rows)


def job_detail_keyboard(job_id, contest_id, status):
    rows = []
    if status in ("failed", "skipped"):
        rows.append([
            InlineKeyboardButton("🔁 اجرای مجدد", callback_data=f"admin:jretry:{job_id}")
        ])
    if status in ("cancelled", "disabled"):
        rows.append([
            InlineKeyboardButton("▶️ فعال‌سازی مجدد", callback_data=f"admin:jretry:{job_id}")
        ])
    if status in ("pending", "failed"):
        rows.append([
            InlineKeyboardButton("⛔ غیرفعال‌کردن", callback_data=f"admin:jdisable:{job_id}")
        ])
    rows.append([
        InlineKeyboardButton("🔙 فهرست زمان‌بندی", callback_data=f"admin:jobs:{contest_id}")
    ])
    return InlineKeyboardMarkup(rows)