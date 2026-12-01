from datetime import datetime, timezone

import asyncpg

from app.config import Config
from app.services.audit_service import AuditService
from app.services.image_service import ImageService
from app.services.violation_service import ViolationService


ALLOWED_STATUS_TRANSITIONS = {
    "scheduled": {"active", "cancelled"},
    "active": {"judging", "cancelled"},
    "judging": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


class _SubmissionRejected(Exception):
    """Internal: a rejected upload that must also be recorded for review."""

    def __init__(self, kind, message, related_submission_id, details):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.related_submission_id = related_submission_id
        self.details = details


class ContestService:
    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    @staticmethod
    def allowed_transitions(status):
        return ALLOWED_STATUS_TRANSITIONS.get(status, set())

    async def get_active_contest(self):
        return await self.db.fetchrow(
            """
            SELECT *
            FROM contests
            WHERE status = 'active'
              AND starts_at <= NOW()
              AND submissions_close_at > NOW()
            ORDER BY starts_at DESC
            LIMIT 1
            """
        )

    async def get_current_contest(self):
        return await self.db.fetchrow(
            """
            SELECT *
            FROM contests
            WHERE status IN ('active', 'judging', 'completed')
            ORDER BY starts_at DESC
            LIMIT 1
            """
        )

    async def list_contests(self, limit=10):
        limit = min(max(1, limit), 50)
        return await self.db.fetch(
            """
            SELECT id, title, status, starts_at
            FROM contests
            ORDER BY starts_at DESC
            LIMIT $1
            """,
            limit,
        )

    async def get_contest_stats(self, contest_id):
        return await self.db.fetchrow(
            """
            SELECT
                (SELECT COUNT(*) FROM registrations
                 WHERE contest_id = $1 AND status = 'active') AS registrations,
                (SELECT COUNT(*) FROM submissions
                 WHERE contest_id = $1 AND status != 'deleted') AS submissions
            """,
            contest_id,
        )

    async def get_user_photo_count(self, contest_id, user_id):
        return await self.db.fetchrow(
            """
            SELECT COUNT(*) AS total
            FROM submissions
            WHERE contest_id = $1
              AND user_id = $2
              AND status != 'deleted'
            """,
            contest_id,
            user_id,
        )

    async def is_registered(self, contest_id, user_id):
        return bool(
            await self.db.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1 FROM registrations
                    WHERE contest_id = $1 AND user_id = $2
                      AND status = 'active'
                )
                """,
                contest_id,
                user_id,
            )
        )

    async def join_contest(self, contest_id, user_id):
        contest = await self.get_active_contest()
        if not contest or contest["id"] != contest_id:
            raise ValueError("ثبت‌نام در این مسابقه امکان‌پذیر نیست.")
        profile = await self.db.fetchrow(
            """
            SELECT artistic_name, full_name, age, email
            FROM users
            WHERE telegram_id = $1 AND is_active = TRUE
            """,
            user_id,
        )
        if not profile or not all(
            (profile["artistic_name"], profile["full_name"], profile["age"], profile["email"])
        ):
            raise ValueError("ابتدا باید پروفایل خود را تکمیل کنید.")

        row = await self.db.fetchrow(
            """
            INSERT INTO registrations (contest_id, user_id, status)
            VALUES ($1, $2, 'active')
            ON CONFLICT (contest_id, user_id) WHERE status = 'active'
            DO NOTHING
            RETURNING id
            """,
            contest_id,
            user_id,
        )
        if not row:
            raise ValueError("شما قبلاً در این مسابقه ثبت‌نام کرده‌اید.")
        return True

    async def leave_contest(self, contest_id, user_id):
        """Cancel a registration until submissions close, if no active photos."""
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                # Same lock order as add_submission (user, then contest).
                await connection.fetchval(
                    "SELECT telegram_id FROM users WHERE telegram_id = $1 FOR UPDATE",
                    user_id,
                )
                contest = await connection.fetchrow(
                    """
                    SELECT id FROM contests
                    WHERE id = $1
                      AND status IN ('scheduled', 'active')
                      AND submissions_close_at > NOW()
                    FOR UPDATE
                    """,
                    contest_id,
                )
                if not contest:
                    raise ValueError("لغو ثبت‌نام در این مرحله ممکن نیست.")

                photos = await connection.fetchval(
                    """
                    SELECT COUNT(*) FROM submissions
                    WHERE contest_id = $1 AND user_id = $2
                      AND status != 'deleted'
                    """,
                    contest_id,
                    user_id,
                )
                if photos:
                    raise ValueError(
                        "ابتدا آثار ارسال‌شده خود را حذف کنید، سپس ثبت‌نام را لغو کنید."
                    )

                row = await connection.fetchrow(
                    """
                    UPDATE registrations
                    SET status = 'cancelled'
                    WHERE contest_id = $1 AND user_id = $2
                      AND status = 'active'
                    RETURNING id
                    """,
                    contest_id,
                    user_id,
                )
                if not row:
                    raise ValueError("شما در این مسابقه ثبت‌نام نکرده‌اید.")
                return True

    async def update_contest_status(self, contest_id, new_status, actor_id=None):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                current = await connection.fetchrow(
                    """
                    SELECT status, submissions_close_at
                    FROM contests
                    WHERE id = $1
                    FOR UPDATE
                    """,
                    contest_id,
                )
                if not current:
                    raise ValueError("مسابقه پیدا نشد.")

                allowed = self.allowed_transitions(current["status"])
                if new_status not in allowed:
                    raise ValueError(
                        f"انتقال از «{current['status']}» به «{new_status}» مجاز نیست."
                    )

                if new_status == "active":
                    if current["submissions_close_at"] <= datetime.now(timezone.utc):
                        raise ValueError("مهلت ارسال این مسابقه گذشته است.")
                    other = await connection.fetchrow(
                        """
                        SELECT id FROM contests
                        WHERE status IN ('active', 'judging') AND id != $1
                        LIMIT 1
                        FOR UPDATE
                        """,
                        contest_id,
                    )
                    if other:
                        raise ValueError("ابتدا مسابقه فعال قبلی را ببندید.")

                updated = await connection.fetchrow(
                    "UPDATE contests SET status = $2 WHERE id = $1 RETURNING *",
                    contest_id,
                    new_status,
                )

                if actor_id is not None:
                    await self.audit.log(
                        actor_id,
                        "contest.status_change",
                        "contest",
                        contest_id,
                        {"from": current["status"], "to": new_status},
                        connection=connection,
                    )
                return updated

    async def add_submission(
        self, contest_id, user_id, file_id, file_unique_id, image_data
    ):
        try:
            async with self.db.pool.acquire() as connection:
                async with connection.transaction():
                    user = await connection.fetchrow(
                        """
                        SELECT telegram_id FROM users
                        WHERE telegram_id = $1 AND is_active = TRUE
                        FOR UPDATE
                        """,
                        user_id,
                    )
                    if not user:
                        raise ValueError("پروفایل کاربر معتبر نیست.")

                    contest = await connection.fetchrow(
                        """
                        SELECT id FROM contests
                        WHERE id = $1 AND status = 'active'
                          AND starts_at <= NOW()
                          AND submissions_close_at > NOW()
                        FOR UPDATE
                        """,
                        contest_id,
                    )
                    if not contest:
                        raise ValueError("مهلت ارسال عکس به پایان رسیده است.")

                    registered = await connection.fetchval(
                        """
                        SELECT EXISTS (
                            SELECT 1 FROM registrations
                            WHERE contest_id = $1 AND user_id = $2
                              AND status = 'active'
                        )
                        """,
                        contest_id,
                        user_id,
                    )
                    if not registered:
                        raise ValueError(
                            "ابتدا از بخش «شرکت در مسابقه» وارد مسابقه شوید."
                        )

                    count = await connection.fetchval(
                        """
                        SELECT COUNT(*) FROM submissions
                        WHERE contest_id = $1 AND user_id = $2
                          AND status != 'deleted'
                        """,
                        contest_id,
                        user_id,
                    )
                    if count >= Config.MAX_PHOTOS_PER_USER:
                        raise ValueError(
                            f"شما قبلاً {Config.MAX_PHOTOS_PER_USER} عکس ارسال کرده‌اید."
                        )

                    duplicate_file = await connection.fetchrow(
                        """
                        SELECT id, user_id FROM submissions
                        WHERE contest_id = $1 AND file_unique_id = $2
                          AND status != 'deleted'
                        LIMIT 1
                        """,
                        contest_id,
                        file_unique_id,
                    )
                    if duplicate_file:
                        message = "این عکس قبلاً در مسابقه ارسال شده است."
                        if duplicate_file["user_id"] != user_id:
                            raise _SubmissionRejected(
                                "duplicate_image",
                                message,
                                duplicate_file["id"],
                                f"عکس ارسالی با اثر {duplicate_file['id']} "
                                f"(کاربر {duplicate_file['user_id']}) یکسان است.",
                            )
                        raise ValueError(message)

                    existing_hashes = await connection.fetch(
                        """
                        SELECT id, user_id, perceptual_hash FROM submissions
                        WHERE contest_id = $1 AND status != 'deleted'
                          AND perceptual_hash IS NOT NULL
                        """,
                        contest_id,
                    )
                    for existing in existing_hashes:
                        if ImageService.is_similar(
                            image_data["perceptual_hash"], existing["perceptual_hash"]
                        ):
                            message = "تصویری بسیار مشابه قبلاً در مسابقه ثبت شده است."
                            if existing["user_id"] != user_id:
                                raise _SubmissionRejected(
                                    "similar_image",
                                    message,
                                    existing["id"],
                                    f"عکس ارسالی با اثر {existing['id']} "
                                    f"(کاربر {existing['user_id']}) بسیار مشابه است.",
                                )
                            raise ValueError(message)

                    return await connection.fetchrow(
                        """
                        INSERT INTO submissions (
                            contest_id, user_id, file_id, file_unique_id,
                            file_hash, perceptual_hash, image_width, image_height,
                            status
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'submitted')
                        RETURNING id, created_at
                        """,
                        contest_id,
                        user_id,
                        file_id,
                        file_unique_id,
                        image_data["sha256"],
                        image_data["perceptual_hash"],
                        image_data["width"],
                        image_data["height"],
                    )
        except asyncpg.UniqueViolationError:
            raise ValueError("این عکس قبلاً در مسابقه ارسال شده است.")
        except _SubmissionRejected as rejected:
            # The transaction was rolled back; record the report separately.
            try:
                await ViolationService(self.db).record_auto(
                    user_id,
                    contest_id,
                    rejected.kind,
                    file_id=file_id,
                    related_submission_id=rejected.related_submission_id,
                    details=rejected.details,
                )
            except Exception:
                # Never let report logging hide the user-facing rejection.
                import logging

                logging.getLogger(__name__).exception(
                    "Could not record automatic violation report"
                )
            raise ValueError(rejected.message)

    async def get_user_submissions(self, contest_id, user_id):
        return await self.db.fetch(
            """
            SELECT s.id, s.file_id, s.created_at, s.status,
                   c.title AS contest_title, c.theme AS contest_theme
            FROM submissions s
            JOIN contests c ON c.id = s.contest_id
            WHERE s.contest_id = $1 AND s.user_id = $2
              AND s.status != 'deleted'
            ORDER BY s.created_at ASC
            """,
            contest_id,
            user_id,
        )

    async def get_personal_archive(self, user_id, page=0, page_size=5):
        page = max(0, page)
        page_size = min(max(1, page_size), 50)
        rows = await self.db.fetch(
            """
            SELECT s.id, s.file_id, s.created_at, s.ai_score, s.final_score,
                   s.final_rank, s.judge_notes,
                   c.title AS contest_title, c.theme AS contest_theme,
                   c.status AS contest_status
            FROM submissions s
            JOIN contests c ON c.id = s.contest_id
            WHERE s.user_id = $1 AND s.status != 'deleted'
            ORDER BY s.created_at DESC
            LIMIT $2 OFFSET $3
            """,
            user_id,
            page_size,
            page * page_size,
        )
        total = await self.db.fetchval(
            """
            SELECT COUNT(*) FROM submissions
            WHERE user_id = $1 AND status != 'deleted'
            """,
            user_id,
        )
        return rows, total

    async def delete_submission(self, submission_id, user_id):
        result = await self.db.fetchrow(
            """
            UPDATE submissions AS s
            SET status = 'deleted', updated_at = NOW()
            FROM contests AS c
            WHERE s.id = $1 AND s.user_id = $2
              AND s.contest_id = c.id AND s.status = 'submitted'
              AND c.status = 'active' AND c.submissions_close_at > NOW()
            RETURNING s.id
            """,
            submission_id,
            user_id,
        )
        if not result:
            raise ValueError("این عکس قابل حذف نیست یا متعلق به شما نیست.")
        return True

    async def get_contest_by_id(self, contest_id):
        return await self.db.fetchrow(
            "SELECT * FROM contests WHERE id = $1", contest_id
        )

    async def create_contest(
        self,
        title,
        theme,
        description,
        rules,
        starts_at,
        submissions_close_at,
        judging_at=None,
        results_at=None,
        actor_id=None,
    ):
        if starts_at >= submissions_close_at:
            raise ValueError("زمان پایان باید بعد از زمان شروع باشد.")
        if judging_at is not None and judging_at < submissions_close_at:
            raise ValueError("زمان داوری باید بعد از پایان مهلت ارسال باشد.")
        results_floor = judging_at or submissions_close_at
        if results_at is not None and results_at < results_floor:
            raise ValueError("زمان اعلام نتایج باید بعد از زمان داوری باشد.")

        now = datetime.now(timezone.utc)
        if submissions_close_at <= now:
            raise ValueError("مهلت ارسال نباید در گذشته باشد.")

        status = "active" if starts_at <= now else "scheduled"

        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                if status == "active":
                    existing = await connection.fetchrow(
                        """
                        SELECT id FROM contests
                        WHERE status IN ('active', 'judging')
                        LIMIT 1 FOR UPDATE
                        """
                    )
                    if existing:
                        raise ValueError("ابتدا مسابقه فعال قبلی را ببندید.")

                contest = await connection.fetchrow(
                    """
                    INSERT INTO contests (
                        title, theme, description, rules, starts_at,
                        submissions_close_at, judging_at, results_at, status
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                    RETURNING *
                    """,
                    title,
                    theme,
                    description,
                    rules,
                    starts_at,
                    submissions_close_at,
                    judging_at,
                    results_at,
                    status,
                )

                if actor_id is not None:
                    await self.audit.log(
                        actor_id,
                        "contest.create",
                        "contest",
                        contest["id"],
                        {"title": title, "status": status},
                        connection=connection,
                    )
                return contest