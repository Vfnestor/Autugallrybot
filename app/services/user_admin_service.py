from app.config import Config
from app.services.audit_service import AuditService


OPEN_CONTEST_STATUSES = ("scheduled", "active", "judging")


class UserAdminService:
    PAGE_SIZE = 8

    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    async def get_counts(self):
        return await self.db.fetchrow(
            """
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE is_blocked) AS blocked
            FROM users
            """
        )

    async def list_users(self, page=0, blocked_only=False):
        page = max(0, page)
        # `where` is a constant fragment, never user input.
        where = "WHERE is_blocked = TRUE" if blocked_only else ""
        rows = await self.db.fetch(
            f"""
            SELECT telegram_id, artistic_name, full_name, username, is_blocked
            FROM users
            {where}
            ORDER BY created_at DESC, telegram_id DESC
            LIMIT $1 OFFSET $2
            """,
            self.PAGE_SIZE,
            page * self.PAGE_SIZE,
        )
        total = await self.db.fetchval(f"SELECT COUNT(*) FROM users {where}")
        return rows, total

    async def search_users(self, term, limit=8):
        term = (term or "").strip().lstrip("@")[:100]
        if not term:
            return []

        telegram_id = int(term) if term.isdigit() and len(term) <= 15 else None
        escaped = (
            term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        pattern = f"%{escaped}%"

        return await self.db.fetch(
            """
            SELECT telegram_id, artistic_name, full_name, username, is_blocked
            FROM users
            WHERE telegram_id = $2
               OR artistic_name ILIKE $1
               OR full_name ILIKE $1
               OR username ILIKE $1
               OR email ILIKE $1
            ORDER BY created_at DESC
            LIMIT $3
            """,
            pattern,
            telegram_id,
            limit,
        )

    async def get_profile(self, telegram_id):
        return await self.db.fetchrow(
            """
            SELECT u.telegram_id, u.username, u.artistic_name, u.full_name,
                   u.age, u.email, u.created_at, u.is_blocked,
                   u.blocked_reason, u.blocked_at,
                   (SELECT COUNT(*) FROM submissions s
                    WHERE s.user_id = u.telegram_id
                      AND s.status != 'deleted') AS submissions,
                   (SELECT COUNT(*) FROM registrations r
                    WHERE r.user_id = u.telegram_id
                      AND r.status = 'active') AS registrations,
                   (SELECT COUNT(*) FROM violation_reports v
                    WHERE v.user_id = u.telegram_id
                      AND v.status = 'open') AS open_reports
            FROM users u
            WHERE u.telegram_id = $1
            """,
            telegram_id,
        )

    async def block_user(self, user_id, reason, actor_id, disqualify=False):
        reason = (reason or "").strip()
        if not 3 <= len(reason) <= 300:
            raise ValueError("دلیل باید بین ۳ تا ۳۰۰ کاراکتر باشد.")
        if user_id in Config.ADMIN_IDS:
            raise ValueError("مسدودسازی مدیران ممکن نیست.")

        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                user = await connection.fetchrow(
                    """
                    SELECT is_blocked FROM users
                    WHERE telegram_id = $1 FOR UPDATE
                    """,
                    user_id,
                )
                if not user:
                    raise ValueError("کاربر پیدا نشد.")
                if user["is_blocked"]:
                    raise ValueError("این کاربر قبلاً مسدود شده است.")

                await connection.execute(
                    """
                    UPDATE users
                    SET is_blocked = TRUE, blocked_reason = $2,
                        blocked_at = NOW(), blocked_by = $3,
                        updated_at = NOW()
                    WHERE telegram_id = $1
                    """,
                    user_id,
                    reason,
                    actor_id,
                )

                disqualified = 0
                if disqualify:
                    # Lock order: contests first, then submissions.
                    await connection.fetch(
                        """
                        SELECT id FROM contests
                        WHERE status = ANY($2::text[])
                          AND id IN (
                              SELECT contest_id FROM submissions
                              WHERE user_id = $1 AND status = 'submitted'
                          )
                        ORDER BY id
                        FOR UPDATE
                        """,
                        user_id,
                        list(OPEN_CONTEST_STATUSES),
                    )
                    rows = await connection.fetch(
                        """
                        SELECT s.id, s.contest_id, s.is_finalist
                        FROM submissions s
                        JOIN contests c ON c.id = s.contest_id
                        WHERE s.user_id = $1 AND s.status = 'submitted'
                          AND c.status = ANY($2::text[])
                        FOR UPDATE OF s
                        """,
                        user_id,
                        list(OPEN_CONTEST_STATUSES),
                    )
                    if rows:
                        await connection.execute(
                            """
                            UPDATE submissions
                            SET status = 'disqualified', is_finalist = FALSE,
                                final_rank = NULL, updated_at = NOW()
                            WHERE id = ANY($1::bigint[])
                            """,
                            [row["id"] for row in rows],
                        )
                        disqualified = len(rows)

                        finalist_contests = list(
                            {row["contest_id"] for row in rows if row["is_finalist"]}
                        )
                        if finalist_contests:
                            # A finalist was removed: ranks must be redone.
                            await connection.execute(
                                """
                                UPDATE submissions SET final_rank = NULL
                                WHERE contest_id = ANY($1::bigint[])
                                  AND final_rank IS NOT NULL
                                """,
                                finalist_contests,
                            )

                await self.audit.log(
                    actor_id,
                    "user.block",
                    "user",
                    user_id,
                    {
                        "reason": reason,
                        "disqualify": disqualify,
                        "disqualified": disqualified,
                    },
                    connection=connection,
                )
                return disqualified

    async def unblock_user(self, user_id, actor_id):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    UPDATE users
                    SET is_blocked = FALSE, blocked_reason = NULL,
                        blocked_at = NULL, blocked_by = NULL,
                        updated_at = NOW()
                    WHERE telegram_id = $1 AND is_blocked = TRUE
                    RETURNING telegram_id
                    """,
                    user_id,
                )
                if not row:
                    raise ValueError("این کاربر مسدود نیست یا پیدا نشد.")
                await self.audit.log(
                    actor_id,
                    "user.unblock",
                    "user",
                    user_id,
                    {},
                    connection=connection,
                )
                return True