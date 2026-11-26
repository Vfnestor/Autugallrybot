import asyncio

from aiogram import Bot
from aiogram import Dispatcher

from config import BOT_TOKEN

from handlers.start import router as start_router


async def main():

    bot = Bot(
        token=BOT_TOKEN
    )

    dp = Dispatcher()

    dp.include_router(
        start_router
    )

    print("✅ Bot Started")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
