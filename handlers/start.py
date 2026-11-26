
from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from keyboards.main_menu import main_menu

router = Router()


@router.message(CommandStart())
async def start_handler(message: Message):

    text = """
📸 به لیگ مسابقات عکاسی خوش آمدید.

از منوی زیر استفاده کنید.
"""

    await message.answer(
        text=text,
        reply_markup=main_menu
    )
