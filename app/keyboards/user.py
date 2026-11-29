
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu():

    keyboard = [

        [
            InlineKeyboardButton(
                "📸 شرکت در مسابقه",
                callback_data="menu:contest"
            )
        ],

        [
            InlineKeyboardButton(
                "👤 پروفایل من",
                callback_data="menu:profile"
            ),

            InlineKeyboardButton(
                "🏆 رتبه‌بندی",
                callback_data="menu:leaderboard"
            )
        ],

        [
            InlineKeyboardButton(
                "🖼 گالری افتخارات",
                callback_data="menu:gallery"
            )
        ],

        [
            InlineKeyboardButton(
                "📚 آرشیو مسابقات",
                callback_data="menu:archive"
            ),

            InlineKeyboardButton(
                "📷 آثار من",
                callback_data="menu:my_photos"
            )
        ],

        [
            InlineKeyboardButton(
                "📜 قوانین مسابقه",
                callback_data="menu:rules"
            )
        ],

        [
            InlineKeyboardButton(
                "ℹ️ راهنمای ربات",
                callback_data="menu:help"
            )
        ]

    ]

    return InlineKeyboardMarkup(keyboard)
