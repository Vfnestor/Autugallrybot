from datetime import datetime, timezone

from app.services.audit_service import AuditService


TEXT_FIELDS = ("title", "theme", "description", "rules")
TIME_FIELDS = ("starts_at", "submissions_close_at", "judging_at", "results_at")
NULLABLE_FIELDS = {"description", "rules", "judging_at", "results_at"}


def _clip(value, limit=500):
    if value is None:
        return None
    return str(value)[:limit]


class ContestAdminService:
    """Admin-side editing of contest data (whitelisted fields, audited)."""

    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    @staticmethod
    def editable_fields(status):
        if status in ("scheduled", "active"):
            return list(TEXT_FIELDS + TIME_FIELDS)
        if status == "judging":
            return list(TEXT_FIELDS)
        return []

    @staticmethod
    def _validate_times(contest, field, value):
        times = {name: contest[name] for name in TIME_FIELDS}
        times[field] = value

        starts = times["starts_at"]
        close = times["submissions_close_at"]
        judging = times["judging_at"]
        results = times["results_at"]
        now = datetime.now(timezone.utc)

        if starts >= close:
            raise ValueError("پایان مهلت ارسال باید بعد از زمان شروع باشد.")
        if judging is not None and judging < close:
            raise ValueError("زمان داوری باید بعد از پایان مهلت ارسال باشد.")
        if results is not None and results < (judging or close):
            raise ValueError("زمان اعلام نتایج باید بعد از زمان داوری باشد.")
        if field == "submissions_close_at" and close <= now:
            raise ValueError("پایان مهلت ارسال نباید در گذشته باشد.")
        if field == "starts_at" and contest["status"] == "active" and starts > now:
            raise ValueError(
                "مسابقه فعال است؛ زمان شروع را نمی‌توان به آینده برد."
            )

    async def update_field(self, contest_id, field, value, actor_id):
        if field not in TEXT_FIELDS + TIME_FIELDS:
            raise ValueError("این فیلد قابل ویرایش نیست.")
        if value is None and field not in NULLABLE_FIELDS:
            raise ValueError("این فیلد نمی‌تواند خالی باشد.")
        if field in ("title", "theme") and len(value.strip()) < 3:
            raise ValueError("مقدار واردشده بسیار کوتاه است.")

        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                contest = await connection.fetchrow(
                    "SELECT * FROM contests WHERE id = $1 FOR UPDATE",
                    contest_id,
                )
                if not contest:
                    raise ValueError("مسابقه پیدا نشد.")

                if field not in self.editable_fields(contest["status"]):
                    raise ValueError(
                        "در وضعیت فعلی مسابقه، این فیلد قابل ویرایش نیست."
                    )

                if field in TIME_FIELDS:
                    self._validate_times(contest, field, value)

                old_value = contest[field]

                # `field` is validated against the whitelist above.
                updated = await connection.fetchrow(
                    f"UPDATE contests SET {field} = $2 WHERE id = $1 RETURNING *",
                    contest_id,
                    value,
                )

                await self.audit.log(
                    actor_id,
                    "contest.edit",
                    "contest",
                    contest_id,
                    {
                        "field": field,
                        "old": _clip(old_value),
                        "new": _clip(value),
                    },
                    connection=connection,
                )
                return updated