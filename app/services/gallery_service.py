class GalleryService:
    """Read-only queries for the public archive and hall of fame."""

    ARCHIVE_PAGE_SIZE = 6
    PHOTO_PAGE_SIZE = 5
    TOP_SCORES_LIMIT = 10

    def __init__(self, db):
        self.db = db

    # ------------------------------------------------------------------
    # Contest archive
    # ------------------------------------------------------------------

    async def list_archive(self, page=0):
        page = max(0, page)
        rows = await self.db.fetch(
            """
            SELECT id, title, theme, starts_at
            FROM contests
            WHERE status = 'completed'
            ORDER BY starts_at DESC, id DESC
            LIMIT $1 OFFSET $2
            """,
            self.ARCHIVE_PAGE_SIZE,
            page * self.ARCHIVE_PAGE_SIZE,
        )
        total = await self.db.fetchval(
            "SELECT COUNT(*) FROM contests WHERE status = 'completed'"
        )
        return rows, total

    async def get_archive_contest(self, contest_id):
        contest = await self.db.fetchrow(
            """
            SELECT id, title, theme, description, starts_at
            FROM contests
            WHERE id = $1 AND status = 'completed'
            """,
            contest_id,
        )
        if not contest:
            return None

        stats = await self.db.fetchrow(
            """
            SELECT COUNT(DISTINCT user_id) AS participants,
                   COUNT(*) AS submissions,
                   COUNT(*) FILTER (WHERE is_finalist) AS finalists
            FROM submissions
            WHERE contest_id = $1 AND status = 'submitted'
            """,
            contest_id,
        )
        podium = await self.db.fetch(
            """
            SELECT s.final_rank, s.final_score, u.artistic_name
            FROM submissions s
            JOIN users u ON u.telegram_id = s.user_id
            WHERE s.contest_id = $1 AND s.status = 'submitted'
              AND s.final_rank BETWEEN 1 AND 3
              AND NOT u.is_blocked
            ORDER BY s.final_rank
            """,
            contest_id,
        )
        return {"contest": contest, "stats": stats, "podium": podium}

    async def list_contest_finalists(self, contest_id, page=0):
        page = max(0, page)
        rows = await self.db.fetch(
            """
            SELECT s.id, s.file_id, s.final_rank, s.final_score,
                   u.artistic_name
            FROM submissions s
            JOIN users u ON u.telegram_id = s.user_id
            JOIN contests c ON c.id = s.contest_id
            WHERE s.contest_id = $1 AND c.status = 'completed'
              AND s.status = 'submitted' AND s.final_rank IS NOT NULL
              AND NOT u.is_blocked
            ORDER BY s.final_rank
            LIMIT $2 OFFSET $3
            """,
            contest_id,
            self.PHOTO_PAGE_SIZE,
            page * self.PHOTO_PAGE_SIZE,
        )
        total = await self.db.fetchval(
            """
            SELECT COUNT(*)
            FROM submissions s
            JOIN users u ON u.telegram_id = s.user_id
            JOIN contests c ON c.id = s.contest_id
            WHERE s.contest_id = $1 AND c.status = 'completed'
              AND s.status = 'submitted' AND s.final_rank IS NOT NULL
              AND NOT u.is_blocked
            """,
            contest_id,
        )
        return rows, total

    # ------------------------------------------------------------------
    # Hall of fame
    # ------------------------------------------------------------------

    async def list_winners(self, page=0):
        page = max(0, page)
        rows = await self.db.fetch(
            """
            SELECT s.id, s.file_id, s.final_score,
                   c.title AS contest_title,
                   u.artistic_name, u.telegram_id AS user_id
            FROM submissions s
            JOIN contests c ON c.id = s.contest_id
            JOIN users u ON u.telegram_id = s.user_id
            WHERE s.final_rank = 1 AND s.status = 'submitted'
              AND c.status = 'completed' AND NOT u.is_blocked
            ORDER BY c.starts_at DESC, s.id DESC
            LIMIT $1 OFFSET $2
            """,
            self.PHOTO_PAGE_SIZE,
            page * self.PHOTO_PAGE_SIZE,
        )
        total = await self.db.fetchval(
            """
            SELECT COUNT(*)
            FROM submissions s
            JOIN contests c ON c.id = s.contest_id
            JOIN users u ON u.telegram_id = s.user_id
            WHERE s.final_rank = 1 AND s.status = 'submitted'
              AND c.status = 'completed' AND NOT u.is_blocked
            """
        )
        return rows, total

    async def list_top_scores(self, page=0):
        page = max(0, page)
        offset = page * self.PHOTO_PAGE_SIZE
        limit = max(0, min(self.PHOTO_PAGE_SIZE, self.TOP_SCORES_LIMIT - offset))

        total = await self.db.fetchval(
            """
            SELECT COUNT(*)
            FROM submissions s
            JOIN contests c ON c.id = s.contest_id
            JOIN users u ON u.telegram_id = s.user_id
            WHERE s.final_rank IS NOT NULL AND s.final_score IS NOT NULL
              AND s.status = 'submitted' AND c.status = 'completed'
              AND NOT u.is_blocked
            """
        )
        total = min(total, self.TOP_SCORES_LIMIT)
        if limit == 0:
            return [], total

        rows = await self.db.fetch(
            """
            SELECT s.id, s.file_id, s.final_score, s.final_rank,
                   c.title AS contest_title,
                   u.artistic_name, u.telegram_id AS user_id
            FROM submissions s
            JOIN contests c ON c.id = s.contest_id
            JOIN users u ON u.telegram_id = s.user_id
            WHERE s.final_rank IS NOT NULL AND s.final_score IS NOT NULL
              AND s.status = 'submitted' AND c.status = 'completed'
              AND NOT u.is_blocked
            ORDER BY s.final_score DESC, s.id ASC
            LIMIT $1 OFFSET $2
            """,
            limit,
            offset,
        )
        return rows, total