from app.config import Config


def format_dt(value, fmt="%Y/%m/%d - %H:%M"):
    """Format an aware datetime in the configured TIMEZONE."""
    if value is None:
        return "نامشخص"
    return value.astimezone(Config.TIMEZONE).strftime(fmt)