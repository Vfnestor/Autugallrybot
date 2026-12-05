from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def leaderboard_keyboard(year, years):
    older = [value for value in years if value < year]
    newer = [value for value in years if value > year]

    nav = []
    if older:
        nav.append(
            InlineKeyboardButton(f"⬅️ {max(older)}", callback_data=f"lb:{max(older)}")
        )
    if newer:
        nav.append(
            InlineKeyboardButton(f"{min(newer)} ➡️", callback_data=f"lb:{min(newer)}")
        )

    rows = []
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="contest:home")])
    return InlineKeyboardMarkup(rows)