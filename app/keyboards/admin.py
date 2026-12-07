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
        [InlineKeyboardButton("📅 زمان‌بندی", callback_data="admin:jobs:0")],
        [InlineKeyboardButton("👥 مدیریت کاربران", callback_data="admin:users")],
        [InlineKeyboardButton("🚨 گزارش‌های تخلف", callback_data="admin:reps:open:0")],
        [InlineKeyboardButton("⚙️ تنظیمات", callback_data="admin:settings")],
        [InlineKeyboardButton("📈 آمار", callback_data="admin:stats")],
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


def contest_detail_keyboard(contest_id, allowed_statuses, can_edit=False, status=None):
    rows = []
    if status == "judging":
        rows += [
            [InlineKeyboardButton("⚖️ اجرای داوری / ادامه", callback_data=f"admin:jrun:{contest_id}")],
            [InlineKeyboardButton("📊 وضعیت داوری", callback_data=f"admin:jstat:{contest_id}")],
            [InlineKeyboardButton("🎯 انتخاب آثار برتر", callback_data=f"admin:fin:{contest_id}")],
            [InlineKeyboardButton("🏅 آثار برتر و اصلاح امتیاز", callback_data=f"admin:top:{contest_id}")],
            [InlineKeyboardButton("🔢 تعیین رتبه نهایی", callback_data=f"admin:rank:{contest_id}")],
            [InlineKeyboardButton("📣 انتشار نتایج", callback_data=f"admin:pub:{contest_id}")],
        ]
    elif status == "completed":
        rows += [
            [InlineKeyboardButton("📊 وضعیت داوری", callback_data=f"admin:jstat:{contest_id}")],
            [InlineKeyboardButton("🏅 آثار برتر", callback_data=f"admin:top:{contest_id}")],
            [InlineKeyboardButton("🎖 امتیازهای افتخاری", callback_data=f"admin:awards:{contest_id}")],
        ]
    rows.append([
        InlineKeyboardButton("📈 آمار مسابقه", callback_data=f"admin:cstats:{contest_id}")
    ])
    rows.append([
        InlineKeyboardButton("📅 زمان‌بندی", callback_data=f"admin:jobs:{contest_id}")
    ])
    if can_edit:
        rows.append([
            InlineKeyboardButton(
                "✏️ ویرایش مسابقه",
                callback_data=f"admin:edit:{contest_id}",
            )
        ])
    for allowed in allowed_statuses:
        rows.append([
            InlineKeyboardButton(
                f"انتقال به: {STATUS_LABELS.get(allowed, allowed)}",
                callback_data=f"admin:set:{contest_id}:{allowed}",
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


def confirm_keyboard(yes_data, no_data):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ تأیید", callback_data=yes_data),
            InlineKeyboardButton("❌ انصراف", callback_data=no_data),
        ]
    ])


def finalists_keyboard(rows, contest_id):
    buttons = []
    for position, row in enumerate(rows, 1):
        name = row["artistic_name"] or "—"
        if len(name) > 16:
            name = name[:15] + "…"
        buttons.append([
            InlineKeyboardButton(
                f"{position}. {name} ({row['final_score']})",
                callback_data=f"admin:sub:{row['id']}",
            )
        ])
    buttons.append([
        InlineKeyboardButton("🔙 صفحه مسابقه", callback_data=f"admin:view:{contest_id}")
    ])
    return InlineKeyboardMarkup(buttons)


def finalist_detail_keyboard(submission_id, contest_id, can_adjust):
    rows = []
    if can_adjust:
        rows.append([
            InlineKeyboardButton(
                "✏️ اصلاح امتیاز",
                callback_data=f"admin:adj:{submission_id}",
            )
        ])
    rows.append([
        InlineKeyboardButton("🏅 فهرست آثار برتر", callback_data=f"admin:top:{contest_id}")
    ])
    return InlineKeyboardMarkup(rows)


def adjust_abort_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ انصراف", callback_data="admin:adjabort")]
    ])