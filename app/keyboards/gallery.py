from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def _nav(prefix, page, pages):
    buttons = []
    if page > 0:
        buttons.append(
            InlineKeyboardButton("⬅️ قبلی", callback_data=f"{prefix}:{page - 1}")
        )
    if page < pages - 1:
        buttons.append(
            InlineKeyboardButton("بعدی ➡️", callback_data=f"{prefix}:{page + 1}")
        )
    return buttons


def archive_list_keyboard(items, page, pages):
    """items: list of (contest_id, label)."""
    rows = [
        [InlineKeyboardButton(label, callback_data=f"arc:c:{contest_id}")]
        for contest_id, label in items
    ]
    nav = _nav("arc:list", page, pages)
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="contest:home")])
    return InlineKeyboardMarkup(rows)


def archive_contest_keyboard(contest_id, has_gallery):
    rows = []
    if has_gallery:
        rows.append([
            InlineKeyboardButton(
                "🖼 مشاهده آثار برتر", callback_data=f"arc:w:{contest_id}:0"
            )
        ])
    rows.append([InlineKeyboardButton("📚 فهرست مسابقات", callback_data="arc:list:0")])
    return InlineKeyboardMarkup(rows)


def archive_gallery_keyboard(contest_id, page, pages):
    rows = []
    nav = _nav(f"arc:w:{contest_id}", page, pages)
    if nav:
        rows.append(nav)
    rows.append([
        InlineKeyboardButton("🔙 صفحه مسابقه", callback_data=f"arc:c:{contest_id}")
    ])
    return InlineKeyboardMarkup(rows)


def hall_keyboard(view, page, pages):
    tabs = [
        InlineKeyboardButton(
            ("• " if view == "w" else "") + "🥇 برندگان", callback_data="hof:w:0"
        ),
        InlineKeyboardButton(
            ("• " if view == "t" else "") + "⭐ امتیاز برتر", callback_data="hof:t:0"
        ),
    ]
    rows = [tabs]
    nav = _nav(f"hof:{view}", page, pages)
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="contest:home")])
    return InlineKeyboardMarkup(rows)