from app.services.audit_service import AuditService


class ViolationService:
    PAGE_SIZE = 6
    STATUSES = ("open", "dismissed", "actioned")

    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    async def record_auto(
        self,
        user_id,
        contest_id,
        kind,
        file_id=None,
        related_submission_id=None,
        details=None,
    ):
        """Record (or bump) an automatic report for human review."""
        await self.db.execute(
            """
            INSERT INTO violation_reports (
                source, kind, user_id, contest_id, file_id,
                related_submission_id, details
            )
            VALUES ('auto', $1, $2, $3, $4, $5, $6)
            ON CONFLICT (user_id, contest_id, kind)
                WHERE source = 'auto' AND status = 'open'
            DO UPDATE SET
                occurrences = violation_reports.occurrences + 1,
                details = EXCLUDED.details,
                file_id = EXCLUDED.file_id,
                related_submission_id = EXCLUDED.related_submission_id
            """,
            kind,
            user_id,
            contest_id,
            file_id,
            related_submission_id,
            (details or "")[:1000],
        )

    async def create_manual(self, user_id, details, actor_id):
        details = (details or "").strip()
        if not 5 <= len(details) <= 1000:
            raise ValueError("شرح گزارش باید بین ۵ تا ۱۰۰۰ کاراکتر باشد.")

        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                user = await connection.fetchrow(
                    "SELECT telegram_id FROM users WHERE telegram_id = $1",
                    user_id,
                )
                if not user:
                    raise ValueError("کاربر پیدا نشد.")

                report_id = await connection.fetchval(
                    """
                    INSERT INTO violation_reports (
                        source, kind, user_id, reporter_id, details
                    )
                    VALUES ('admin', 'manual', $1, $2, $3)
                    RETURNING id
                    """,
                    user_id,
                    actor_id,
                    details,
                )
                await self.audit.log(
                    actor_id,
                    "violation.create",
                    "violation_report",
                    report_id,
                    {"user_id": user_id},
                    connection=connection,
                )
                return report_id

    async def list_reports(self, status="open", page=0):
        if status not in self.STATUSES:
            status = "open"
        page = max(0, page)
        rows = await self.db.fetch(
            """
            SELECT v.id, v.kind, v.source, v.status, v.occurrences,
                   v.user_id, v.created_at, u.artistic_name
            FROM violation_reports v
            JOIN users u ON u.telegram_id = v.user_id
            WHERE v.status = $1
            ORDER BY v.created_at DESC, v.id DESC
            LIMIT $2 OFFSET $3
            """,
            status,
            self.PAGE_SIZE,
            page * self.PAGE_SIZE,
        )
        total = await self.db.fetchval(
            "SELECT COUNT(*) FROM violation_reports WHERE status = $1",
            status,
        )
        return rows, total

    async def list_for_user(self, user_id, limit=10):
        return await self.db.fetch(
            """
            SELECT v.id, v.kind, v.source, v.status, v.occurrences,
                   v.user_id, v.created_at, u.artistic_name
            FROM violation_reports v
            JOIN users u ON u.telegram_id = v.user_id
            WHERE v.user_id = $1
            ORDER BY v.created_at DESC, v.id DESC
            LIMIT $2
            """,
            user_id,
            limit,
        )

    async def get_report(self, report_id):
        return await self.db.fetchrow(
            """
            SELECT v.*, u.artistic_name, u.username,
                   c.title AS contest_title,
                   rs.file_id AS related_file_id
            FROM violation_reports v
            JOIN users u ON u.telegram_id = v.user_id
            LEFT JOIN contests c ON c.id = v.contest_id
            LEFT JOIN submissions rs ON rs.id = v.related_submission_id
            WHERE v.id = $1
            """,
            report_id,
        )

    async def count_open(self):
        return await self.db.fetchval(
            "SELECT COUNT(*) FROM violation_reports WHERE status = 'open'"
        )

    async def resolve(self, report_id, new_status, note, actor_id):
        if new_status not in ("dismissed", "actioned"):
            raise ValueError("وضعیت نامعتبر است.")
        note = (note or "").strip()
        if not 3 <= len(note) <= 500:
            raise ValueError("توضیح تصمیم باید بین ۳ تا ۵۰۰ کاراکتر باشد.")

        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    UPDATE violation_reports
                    SET status = $2, resolution = $3,
                        resolved_by = $4, resolved_at = NOW()
                    WHERE id = $1 AND status = 'open'
                    RETURNING id, user_id
                    """,
                    report_id,
                    new_status,
                    note,
                    actor_id,
                )
                if not row:
                    raise ValueError("گزارش پیدا نشد یا قبلاً بررسی شده است.")
                await self.audit.log(
                    actor_id,
                    "violation.resolve",
                    "violation_report",
                    report_id,
                    {"status": new_status, "note": note},
                    connection=connection,
                )
                return row