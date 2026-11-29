
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def profile_menu(is_complete=False):

    keyboard = [
        [
            InlineKeyboardButton(
                "👤 مشاهده پروفایل",
                callback_data="profile:view"
            )
        ],
        [
            InlineKeyboardButton(
                "✏️ ویرایش اطلاعات",
                callback_data="profile:edit"
            )
        ]
    ]

    if not is_complete:
        keyboard.insert(
            0,
            [
                InlineKeyboardButton(
                    "📝 تکمیل ثبت‌نام",
                    callback_data="profile:register"
                )
            ]
        )

    keyboard.append(
        [
            InlineKeyboardButton(
                "🔙 بازگشت به منوی اصلی",
                callback_data="profile:home"
            )
        ]
    )

    return InlineKeyboardMarkup(keyboard)


def cancel_registration_keyboard():

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "❌ انصراف از ثبت‌نام",
                callback_data="profile:cancel"
            )
        ]
    ])
