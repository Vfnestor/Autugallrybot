from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton
)

main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(
                text="🏆 شرکت در مسابقه"
            )
        ],
        [
            KeyboardButton(
                text="👤 پروفایل من"
            )
        ],
        [
            KeyboardButton(
                text="🎯 موضوع هفته"
            )
        ],
        [
            KeyboardButton(
                text="📋 قوانین مسابقه"
            )
        ]
    ],
    resize_keyboard=True
)
