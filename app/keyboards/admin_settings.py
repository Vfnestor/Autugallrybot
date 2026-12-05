from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def settings_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚖️ وزن معیارهای داوری", callback_data="admin:weights")],
        [InlineKeyboardButton("🕒 ساعات چت گروه", callback_data="admin:chat")],
        [InlineKeyboardButton("🔙 منوی مدیریت", callback_data="admin:menu")],
    ])


def weights_keyboard(items):
    """items: list of (key, label, formatted_weight)."""
    rows = [
        [
            InlineKeyboardButton(
                f"{label}: {weight}", callback_data=f"admin:wedit:{key}"
            )
        ]
        for key, label, weight in items
    ]
    rows.append([InlineKeyboardButton("🔄 بازگشت به پیش‌فرض", callback_data="admin:wreset")])
    rows.append([InlineKeyboardButton("🔙 تنظیمات", callback_data="admin:settings")])
    return InlineKeyboardMarkup(rows)


def chat_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ تغییر ساعات", callback_data="admin:chedit")],
        [InlineKeyboardButton("🔄 بازگشت به پیش‌فرض", callback_data="admin:chreset")],
        [InlineKeyboardButton("🔙 تنظیمات", callback_data="admin:settings")],
    ])


def settings_abort_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ انصراف", callback_data="admin:sabort")]
    ])


def stats_keyboard(contests):
    rows = []
    for contest in contests:
        title = contest["title"]
        if len(title) > 26:
            title = title[:25] + "…"
        rows.append([
            InlineKeyboardButton(
                f"📈 {title}", callback_data=f"admin:cstats:{contest['id']}"
            )
        ])
    rows.append([InlineKeyboardButton("🔙 منوی مدیریت", callback_data="admin:menu")])
    return InlineKeyboardMarkup(rows)


def contest_stats_keyboard(contest_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 صفحه مسابقه", callback_data=f"admin:view:{contest_id}")],
        [InlineKeyboardButton("📈 آمار کلی", callback_data="admin:stats")],
    ])