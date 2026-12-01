from telegram import InlineKeyboardButton, InlineKeyboardMarkup


KIND_LABELS = {
    "duplicate_image": "تصویر یکسان با اثر کاربر دیگر",
    "similar_image": "تصویر بسیار مشابه اثر کاربر دیگر",
    "manual": "ثبت دستی مدیر",
}

KIND_SHORT = {
    "duplicate_image": "یکسان",
    "similar_image": "مشابه",
    "manual": "دستی",
}

SOURCE_LABELS = {"auto": "خودکار", "admin": "مدیر", "user": "کاربر"}

REPORT_STATUS_LABELS = {
    "open": "🔴 باز",
    "dismissed": "⚪ ردشده",
    "actioned": "🟢 اقدام‌شده",
}


def users_home_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔍 جستجوی کاربر", callback_data="admin:usearch")],
        [InlineKeyboardButton("📄 آخرین کاربران", callback_data="admin:ulist:0:all")],
        [InlineKeyboardButton("🚫 کاربران مسدودشده", callback_data="admin:ulist:0:blocked")],
        [InlineKeyboardButton("🔙 منوی مدیریت", callback_data="admin:menu")],
    ])


def _user_buttons(rows):
    buttons = []
    for row in rows:
        name = row["artistic_name"] or row["full_name"] or "—"
        if len(name) > 22:
            name = name[:21] + "…"
        mark = "🚫 " if row["is_blocked"] else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{name} ({row['telegram_id']})",
                callback_data=f"admin:u:{row['telegram_id']}",
            )
        ])
    return buttons


def users_list_keyboard(rows, page, total, page_size, list_filter):
    buttons = _user_buttons(rows)
    total_pages = max(1, (total + page_size - 1) // page_size)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ قبلی", callback_data=f"admin:ulist:{page - 1}:{list_filter}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("بعدی ➡️", callback_data=f"admin:ulist:{page + 1}:{list_filter}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin:users")])
    return InlineKeyboardMarkup(buttons)


def users_results_keyboard(rows):
    buttons = _user_buttons(rows)
    buttons.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin:users")])
    return InlineKeyboardMarkup(buttons)


def user_profile_keyboard(user_id, is_blocked):
    rows = []
    if is_blocked:
        rows.append([InlineKeyboardButton("✅ لغو مسدودسازی", callback_data=f"admin:unb:{user_id}")])
    else:
        rows.append([InlineKeyboardButton("🚫 مسدودسازی", callback_data=f"admin:blk:{user_id}")])
    rows.append([InlineKeyboardButton("🚨 ثبت گزارش تخلف", callback_data=f"admin:vrep:{user_id}")])
    rows.append([InlineKeyboardButton("📜 گزارش‌های این کاربر", callback_data=f"admin:ureps:{user_id}")])
    rows.append([InlineKeyboardButton("🔙 کاربران", callback_data="admin:users")])
    return InlineKeyboardMarkup(rows)


def block_confirm_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🚫 فقط مسدود کن", callback_data="admin:blkok:0")],
        [InlineKeyboardButton("🚫 مسدود + حذف آثار مسابقه‌های باز", callback_data="admin:blkok:1")],
        [InlineKeyboardButton("❌ انصراف", callback_data="admin:uabort")],
    ])


def user_abort_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ انصراف", callback_data="admin:uabort")]
    ])


def _report_buttons(rows):
    buttons = []
    for row in rows:
        name = row["artistic_name"] or "—"
        if len(name) > 12:
            name = name[:11] + "…"
        times = f" ×{row['occurrences']}" if row["occurrences"] > 1 else ""
        buttons.append([
            InlineKeyboardButton(
                f"#{row['id']} {KIND_SHORT.get(row['kind'], row['kind'])} • {name}{times}",
                callback_data=f"admin:rep:{row['id']}",
            )
        ])
    return buttons


def reports_list_keyboard(rows, page, total, page_size, status):
    buttons = _report_buttons(rows)

    filters = []
    for key, label in (("open", "باز"), ("dismissed", "ردشده"), ("actioned", "اقدام‌شده")):
        mark = "• " if key == status else ""
        filters.append(InlineKeyboardButton(f"{mark}{label}", callback_data=f"admin:reps:{key}:0"))
    buttons.append(filters)

    total_pages = max(1, (total + page_size - 1) // page_size)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ قبلی", callback_data=f"admin:reps:{status}:{page - 1}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("بعدی ➡️", callback_data=f"admin:reps:{status}:{page + 1}"))
    if nav:
        buttons.append(nav)

    buttons.append([InlineKeyboardButton("🔙 منوی مدیریت", callback_data="admin:menu")])
    return InlineKeyboardMarkup(buttons)


def user_reports_keyboard(rows, user_id):
    buttons = _report_buttons(rows)
    buttons.append([InlineKeyboardButton("👤 پروفایل کاربر", callback_data=f"admin:u:{user_id}")])
    return InlineKeyboardMarkup(buttons)


def report_detail_keyboard(report_id, user_id, is_open):
    rows = []
    if is_open:
        rows.append([
            InlineKeyboardButton("✅ اقدام انجام شد", callback_data=f"admin:rres:{report_id}:a"),
            InlineKeyboardButton("❌ رد گزارش", callback_data=f"admin:rres:{report_id}:d"),
        ])
        rows.append([InlineKeyboardButton("🚫 مسدودسازی کاربر", callback_data=f"admin:blk:{user_id}")])
    rows.append([InlineKeyboardButton("👤 پروفایل کاربر", callback_data=f"admin:u:{user_id}")])
    rows.append([InlineKeyboardButton("🔙 فهرست گزارش‌ها", callback_data="admin:reps:open:0")])
    return InlineKeyboardMarkup(rows)