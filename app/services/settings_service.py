import json
import math
import time

from app.config import Config
from app.services.audit_service import AuditService
from app.services.judging.scoring import (
    CRITERIA_KEYS,
    DEFAULT_WEIGHTS,
    SETTINGS_KEY as WEIGHTS_KEY,
    normalize_weights,
)


CHAT_OPEN_KEY = "chat_open_hour"
CHAT_CLOSE_KEY = "chat_close_hour"
CHAT_CACHE_TTL_SECONDS = 60

_chat_cache = {"value": None, "expires": 0.0}


def invalidate_chat_hours_cache():
    _chat_cache["value"] = None
    _chat_cache["expires"] = 0.0


def _parse_weights(raw):
    """Return (weights, is_custom); falls back to defaults when invalid."""
    if raw:
        try:
            return normalize_weights(json.loads(raw)), True
        except (ValueError, TypeError):
            pass
    return normalize_weights(DEFAULT_WEIGHTS), False


def valid_chat_hours(open_hour, close_hour):
    return (
        isinstance(open_hour, int)
        and isinstance(close_hour, int)
        and 0 <= open_hour < 24
        and 1 <= close_hour <= 24
        and open_hour != close_hour
    )


_UPSERT = """
    INSERT INTO system_settings (setting_key, setting_value, updated_at)
    VALUES ($1, $2, NOW())
    ON CONFLICT (setting_key)
    DO UPDATE SET setting_value = EXCLUDED.setting_value, updated_at = NOW()
"""


class SettingsService:
    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    # ------------------------------------------------------------------
    # Judging weights
    # ------------------------------------------------------------------

    async def get_weights(self):
        raw = await self.db.fetchval(
            "SELECT setting_value FROM system_settings WHERE setting_key = $1",
            WEIGHTS_KEY,
        )
        return _parse_weights(raw)

    async def assert_weights_editable(self, connection=None):
        runner = connection or self.db
        judging = await runner.fetchval(
            "SELECT id FROM contests WHERE status = 'judging' LIMIT 1"
        )
        if judging:
            raise ValueError(
                "یک مسابقه در حال داوری است؛ تغییر وزن‌ها تا پایان آن ممکن نیست."
            )

    async def set_weight(self, criterion_key, value, actor_id):
        if criterion_key not in CRITERIA_KEYS:
            raise ValueError("معیار نامعتبر است.")
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError("وزن باید عدد باشد.")
        if not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError("وزن باید بین ۰ تا ۱۰۰ باشد.")

        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1))", WEIGHTS_KEY
                )
                await self.assert_weights_editable(connection)

                raw = await connection.fetchval(
                    "SELECT setting_value FROM system_settings WHERE setting_key = $1",
                    WEIGHTS_KEY,
                )
                current, _ = _parse_weights(raw)

                updated = dict(current)
                updated[criterion_key] = value
                try:
                    normalize_weights(updated)
                except ValueError:
                    raise ValueError("جمع وزن‌ها باید مثبت بماند.")

                await connection.execute(
                    _UPSERT, WEIGHTS_KEY, json.dumps(updated, ensure_ascii=False)
                )
                await self.audit.log(
                    actor_id,
                    "settings.weight",
                    "setting",
                    None,
                    {
                        "criterion": criterion_key,
                        "old": current[criterion_key],
                        "new": value,
                    },
                    connection=connection,
                )
                return updated

    async def reset_weights(self, actor_id):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1))", WEIGHTS_KEY
                )
                await self.assert_weights_editable(connection)
                await connection.execute(
                    "DELETE FROM system_settings WHERE setting_key = $1",
                    WEIGHTS_KEY,
                )
                await self.audit.log(
                    actor_id,
                    "settings.weights_reset",
                    "setting",
                    None,
                    {},
                    connection=connection,
                )

    # ------------------------------------------------------------------
    # Chat hours
    # ------------------------------------------------------------------

    async def get_chat_hours(self):
        now = time.monotonic()
        if _chat_cache["value"] is not None and _chat_cache["expires"] > now:
            return _chat_cache["value"]

        rows = await self.db.fetch(
            """
            SELECT setting_key, setting_value
            FROM system_settings
            WHERE setting_key = ANY($1::text[])
            """,
            [CHAT_OPEN_KEY, CHAT_CLOSE_KEY],
        )
        stored = {row["setting_key"]: row["setting_value"] for row in rows}

        value = {
            "open": Config.CHAT_OPEN_HOUR,
            "close": Config.CHAT_CLOSE_HOUR,
            "custom": False,
        }
        try:
            open_hour = int(stored[CHAT_OPEN_KEY])
            close_hour = int(stored[CHAT_CLOSE_KEY])
            if valid_chat_hours(open_hour, close_hour):
                value = {"open": open_hour, "close": close_hour, "custom": True}
        except (KeyError, ValueError, TypeError):
            pass

        _chat_cache["value"] = value
        _chat_cache["expires"] = now + CHAT_CACHE_TTL_SECONDS
        return value

    async def set_chat_hours(self, open_hour, close_hour, actor_id):
        if not valid_chat_hours(open_hour, close_hour):
            raise ValueError(
                "ساعت شروع باید ۰ تا ۲۳، ساعت پایان ۱ تا ۲۴ و این دو متفاوت باشند."
            )

        old = await self.get_chat_hours()
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(_UPSERT, CHAT_OPEN_KEY, str(open_hour))
                await connection.execute(_UPSERT, CHAT_CLOSE_KEY, str(close_hour))
                await self.audit.log(
                    actor_id,
                    "settings.chat_hours",
                    "setting",
                    None,
                    {
                        "old": [old["open"], old["close"]],
                        "new": [open_hour, close_hour],
                    },
                    connection=connection,
                )
        invalidate_chat_hours_cache()

    async def reset_chat_hours(self, actor_id):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    "DELETE FROM system_settings WHERE setting_key = ANY($1::text[])",
                    [CHAT_OPEN_KEY, CHAT_CLOSE_KEY],
                )
                await self.audit.log(
                    actor_id,
                    "settings.chat_hours_reset",
                    "setting",
                    None,
                    {},
                    connection=connection,
                )
        invalidate_chat_hours_cache()