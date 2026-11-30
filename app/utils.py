import re
from datetime import datetime

import jdatetime

from app.config import Config


# Persian and Arabic-Indic digits -> ASCII digits.
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

_DATETIME_PATTERN = re.compile(
    r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})\s+(\d{1,2}):(\d{2})$"
)


def format_dt(value, fmt="%Y/%m/%d - %H:%M"):
    """Format an aware datetime (Gregorian) in the configured TIMEZONE."""
    if value is None:
        return "نامشخص"
    return value.astimezone(Config.TIMEZONE).strftime(fmt)


def format_jalali(value, fmt="%Y/%m/%d - %H:%M"):
    """Format an aware datetime as a Jalali date in the configured TIMEZONE."""
    if value is None:
        return "نامشخص"
    local = value.astimezone(Config.TIMEZONE).replace(tzinfo=None)
    return jdatetime.datetime.fromgregorian(datetime=local).strftime(fmt)


def format_dt_both(value):
    """Jalali date followed by the Gregorian date in parentheses."""
    if value is None:
        return "نامشخص"
    return f"{format_jalali(value)} ({format_dt(value)})"


def parse_datetime(text):
    """Parse 'YYYY/MM/DD HH:MM' (Jalali if year < 1700, else Gregorian).

    Persian digits and '-' or '/' separators are accepted. The result is an
    aware datetime in the configured TIMEZONE.
    """
    cleaned = text.strip().translate(_DIGITS)
    match = _DATETIME_PATTERN.match(cleaned)
    if not match:
        raise ValueError("فرمت تاریخ درست نیست.")

    year, month, day, hour, minute = (int(part) for part in match.groups())

    if year < 1300:
        raise ValueError("سال واردشده معتبر نیست.")

    try:
        if year < 1700:
            naive = jdatetime.datetime(year, month, day, hour, minute).togregorian()
        else:
            naive = datetime(year, month, day, hour, minute)
    except ValueError:
        raise ValueError("تاریخ یا ساعت واردشده معتبر نیست.")

    return naive.replace(tzinfo=Config.TIMEZONE)