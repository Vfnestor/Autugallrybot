
import os
import logging

from dotenv import load_dotenv
from zoneinfo import ZoneInfo

load_dotenv()


class Config:

    BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()

    ADMIN_IDS = {
        int(item.strip())
        for item in os.getenv("ADMIN_IDS", "").split(",")
        if item.strip().isdigit()
    }

    CHAT_GROUP_ID = os.getenv("CHAT_GROUP_ID", "").strip()

    CHAT_GROUP_ID = (
        int(CHAT_GROUP_ID)
        if CHAT_GROUP_ID.lstrip("-").isdigit()
        else None
    )

    TIMEZONE_NAME = os.getenv(
        "TIMEZONE",
        "Asia/Tehran"
    )

    TIMEZONE = ZoneInfo(TIMEZONE_NAME)

    MAX_PHOTOS_PER_USER = int(
        os.getenv("MAX_PHOTOS_PER_USER", "3")
    )

    TOP_FINALISTS = int(
        os.getenv("TOP_FINALISTS", "20")
    )

    CHAT_OPEN_HOUR = int(
        os.getenv("CHAT_OPEN_HOUR", "17")
    )

    CHAT_CLOSE_HOUR = int(
        os.getenv("CHAT_CLOSE_HOUR", "24")
    )

    LOG_LEVEL = os.getenv(
        "LOG_LEVEL",
        "INFO"
    ).upper()

    @classmethod
    def validate(cls):

        if not cls.BOT_TOKEN:
            raise ValueError("BOT_TOKEN is missing!")

        if not cls.DATABASE_URL:
            raise ValueError("DATABASE_URL is missing!")

        if not cls.ADMIN_IDS:
            raise ValueError("At least one ADMIN_ID is required!")

        if not 0 <= cls.CHAT_OPEN_HOUR < 24:
            raise ValueError("Invalid CHAT_OPEN_HOUR")

        if not 1 <= cls.CHAT_CLOSE_HOUR <= 24:
            raise ValueError("Invalid CHAT_CLOSE_HOUR")

        if cls.MAX_PHOTOS_PER_USER < 1:
            raise ValueError("MAX_PHOTOS_PER_USER must be positive")

        if cls.TOP_FINALISTS < 1:
            raise ValueError("TOP_FINALISTS must be positive")


logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL, logging.INFO),
    format=(
        "%(asctime)s | "
        "%(levelname)s | "
        "%(name)s | "
        "%(message)s"
    )
)

logger = logging.getLogger("PhotoContestBot")
