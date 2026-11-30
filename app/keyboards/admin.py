from telegram import InlineKeyboardButton, InlineKeyboardMarkup


STATUS_LABELS = {
    "scheduled": "⏳ زمان‌بندی‌شده",
    "active": "🟢 فعال",
    "judging": "⚖️ در حال داوری",
    "completed": "🏁 پایان‌یافته",
    "cancelled": "🚫 لغوشده",
}


FIELD_LABELS = {
    "title": "عنوان",
    "theme": "موضوع",
    "description": "توضیحات",
    "rules": "قوانین",
    "starts_at": "زمان شروع",
    "submissions_close_at": "پایان مهلت ارسال",
    "judging_at": "زمان داوری",
    "results_at": "زمان اعلام نتایج",
}


def admin_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ ساخت مسابقه جدید", callback_data="admin:new")],
        [InlineKeyboardButton("📋 فهرست مسابقات", callback_data="admin:list")],
    ])


def abort_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ انصراف", callback_data="admin:abort")]
    ])


def confirm_create_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ ثبت مسابقه", callback_data="admin:create")],
        [InlineKeyboardButton("❌ انصراف", callback_data="admin:abort")],
    ])


def contests_list_keyboard(contests):
    rows = []
    for contest in contests:
        label = STATUS_LABELS.get(contest["status"], contest["status"])
        title = contest["title"]
        if len(title) > 28:
            title = title[:27] + "…"
        rows.append([
            InlineKeyboardButton(
                f"{label} | {title}",
                callback_data=f"admin:view:{contest['id']}",
            )
        ])
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin:menu")])
    return InlineKeyboardMarkup(rows)


def contest_detail_keyboard(contest_id, allowed_statuses, can_edit=False):
    rows = []
    if can_edit:
        rows.append([
            InlineKeyboardButton(
                "✏️ ویرایش مسابقه",
                callback_data=f"admin:edit:{contest_id}",
            )
        ])
    for status in allowed_statuses:
        rows.append([
            InlineKeyboardButton(
                f"انتقال به: {STATUS_LABELS.get(status, status)}",
                callback_data=f"admin:set:{contest_id}:{status}",
            )
        ])
    rows.append([InlineKeyboardButton("📋 فهرست مسابقات", callback_data="admin:list")])
    rows.append([InlineKeyboardButton("🔙 منوی مدیریت", callback_data="admin:menu")])
    return InlineKeyboardMarkup(rows)


def edit_fields_keyboard(contest_id, fields):
    rows = []
    for field in fields:
        rows.append([
            InlineKeyboardButton(
                FIELD_LABELS.get(field, field),
                callback_data=f"admin:ef:{contest_id}:{field}",
            )
        ])
    rows.append([
        InlineKeyboardButton("🔙 بازگشت", callback_data=f"admin:view:{contest_id}")
    ])
    return InlineKeyboardMarkup(rows)


def confirm_status_keyboard(contest_id, new_status):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ تأیید",
                callback_data=f"admin:ok:{contest_id}:{new_status}",
            ),
            InlineKeyboardButton(
                "❌ انصراف",
                callback_data=f"admin:view:{contest_id}",
            ),
        ]
    ])