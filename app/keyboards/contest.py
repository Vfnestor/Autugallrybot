
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def contest_menu():

    keyboard = [
        [
            InlineKeyboardButton(
                "🏁 ورود به مسابقه",
                callback_data="contest:join"
            )
        ],
        [
            InlineKeyboardButton(
                "📷 ارسال عکس",
                callback_data="contest:send"
            )
        ],
        [
            InlineKeyboardButton(
                "🖼 آثار من در این مسابقه",
                callback_data="contest:my"
            )
        ],
        [
            InlineKeyboardButton(
                "📚 آرشیو شخصی من",
                callback_data="contest:archive"
            )
        ],
        [
            InlineKeyboardButton(
                "🔙 بازگشت",
                callback_data="contest:home"
            )
        ]
    ]

    return InlineKeyboardMarkup(keyboard)


def submission_actions(submission_id):

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🗑 حذف این عکس",
                callback_data=f"contest:delete:{submission_id}"
            )
        ]
    ])


def archive_navigation(page=0, total_pages=1):

    buttons = []

    if page > 0:
        buttons.append(
            InlineKeyboardButton(
                "⬅️ قبلی",
                callback_data=f"contest:archive:{page-1}"
            )
        )

    if page < total_pages - 1:
        buttons.append(
            InlineKeyboardButton(
                "بعدی ➡️",
                callback_data=f"contest:archive:{page+1}"
            )
        )

    keyboard = []

    if buttons:
        keyboard.append(buttons)

    keyboard.append([
        InlineKeyboardButton(
            "🔙 بازگشت",
            callback_data="contest:home"
        )
    ])

    return InlineKeyboardMarkup(keyboard)
