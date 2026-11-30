import logging
import os
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

load_dotenv()


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name, str(default)).strip()
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


class Config:
    BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
    ADMIN_IDS = {
        int(item.strip())
        for item in os.getenv("ADMIN_IDS", "").split(",")
        if item.strip().isdigit()
    }

    _CHAT_GROUP_ID = os.getenv("CHAT_GROUP_ID", "").strip()
    CHAT_GROUP_ID = (
        int(_CHAT_GROUP_ID)
        if _CHAT_GROUP_ID.lstrip("-").isdigit()
        else None
    )

    TIMEZONE_NAME = os.getenv("TIMEZONE", "Asia/Tehran").strip()
    try:
        TIMEZONE = ZoneInfo(TIMEZONE_NAME)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown TIMEZONE: {TIMEZONE_NAME}") from exc

    MAX_PHOTOS_PER_USER = _int_env("MAX_PHOTOS_PER_USER", 3)
    MAX_FILE_SIZE_MB = _int_env("MAX_FILE_SIZE_MB", 10)
    TOP_FINALISTS = _int_env("TOP_FINALISTS", 20)
    CHAT_OPEN_HOUR = _int_env("CHAT_OPEN_HOUR", 17)
    CHAT_CLOSE_HOUR = _int_env("CHAT_CLOSE_HOUR", 24)
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()

    @classmethod
    def validate(cls):
        if not cls.BOT_TOKEN:
            raise ValueError("BOT_TOKEN is missing")
        if not cls.DATABASE_URL:
            raise ValueError("DATABASE_URL is missing")
        if not cls.ADMIN_IDS:
            raise ValueError("At least one valid ADMIN_ID is required")
        if not 0 <= cls.CHAT_OPEN_HOUR < 24:
            raise ValueError("CHAT_OPEN_HOUR must be between 0 and 23")
        if not 1 <= cls.CHAT_CLOSE_HOUR <= 24:
            raise ValueError("CHAT_CLOSE_HOUR must be between 1 and 24")
        # OPEN > CLOSE is allowed (overnight chat, e.g. 20 -> 2).
        if cls.CHAT_OPEN_HOUR == cls.CHAT_CLOSE_HOUR:
            raise ValueError("CHAT_OPEN_HOUR and CHAT_CLOSE_HOUR must differ")
        if cls.MAX_PHOTOS_PER_USER < 1:
            raise ValueError("MAX_PHOTOS_PER_USER must be positive")
        # Telegram Bot API cannot download files larger than 20 MB.
        if not 1 <= cls.MAX_FILE_SIZE_MB <= 20:
            raise ValueError("MAX_FILE_SIZE_MB must be between 1 and 20")
        if cls.TOP_FINALISTS < 1:
            raise ValueError("TOP_FINALISTS must be positive")


logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("PhotoContestBot")