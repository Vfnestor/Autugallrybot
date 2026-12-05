from decimal import Decimal

from app.config import Config
from app.services.audit_service import AuditService
from app.services.awards_service import AwardsService, current_jalali_year


class IncompleteJudgingError(ValueError):
    """Some submissions are not judged yet (pending or failed)."""

    def __init__(self, unfinished):
        super().__init__(
            f"{unfinished} اثر هنوز داوری نشده یا داوری آن ناموفق بوده است."
        )
        self.unfinished = unfinished


class FinalistService:
    """Top-N selection, score adjustment, ranking and result publication."""

    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    @staticmethod
    async def _lock_judging_contest(connection, contest_id, check_running=True):
        contest = await connection.fetchrow(
            "SELECT id, status FROM contests WHERE id = $1 FOR UPDATE",
            contest_id,
        )
        if not contest:
            raise ValueError("مسابقه پیدا نشد.")
        if contest["status"] != "judging":
            raise ValueError(
                "این عملیات فقط در وضعیت «در حال داوری» ممکن است."
            )
        if check_running:
            running = await connection.fetchval(
                """
                SELECT id FROM judging_runs
                WHERE contest_id = $1 AND status = 'running'
                  AND heartbeat_at >= NOW() - INTERVAL '10 minutes'
                """,
                contest_id,
            )
            if running:
                raise ValueError("داوری هم‌اکنون در حال اجراست؛ پس از پایان آن تلاش کنید.")
        return contest

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------

    async def select_finalists(self, contest_id, actor_id, allow_incomplete=False):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                await self._lock_judging_contest(connection, contest_id)

                rows = await connection.fetch(
                    """
                    SELECT judging_status, COUNT(*) AS total
                    FROM submissions
                    WHERE contest_id = $1 AND status = 'submitted'
                    GROUP BY judging_status
                    """,
                    contest_id,
                )
                counts = {"pending": 0, "processing": 0, "done": 0, "failed": 0}
                for row in rows:
                    counts[row["judging_status"]] = row["total"]

                if counts["done"] == 0:
                    raise ValueError("هیچ اثر داوری‌شده‌ای وجود ندارد.")
                if counts["processing"]:
                    raise ValueError("داوری هنوز در حال پردازش است.")

                unfinished = counts["pending"] + counts["failed"]
                if unfinished and not allow_incomplete:
                    raise IncompleteJudgingError(unfinished)

                adjustments = await connection.fetchval(
                    "SELECT COUNT(*) FROM score_adjustments WHERE contest_id = $1",
                    contest_id,
                )
                ranked = await connection.fetchval(
                    """
                    SELECT COUNT(*) FROM submissions
                    WHERE contest_id = $1 AND final_rank IS NOT NULL
                    """,
                    contest_id,
                )
                if adjustments or ranked:
                    raise ValueError(
                        "پس از اصلاح امتیاز یا تعیین رتبه، انتخاب مجدد ممکن نیست."
                    )

                await connection.execute(
                    """
                    UPDATE submissions
                    SET is_finalist = FALSE, final_score = NULL
                    WHERE contest_id = $1
                    """,
                    contest_id,
                )

                selected = await connection.fetch(
                    """
                    SELECT id FROM submissions
                    WHERE contest_id = $1 AND status = 'submitted'
                      AND judging_status = 'done' AND ai_score IS NOT NULL
                    ORDER BY ai_score DESC, created_at ASC, id ASC
                    LIMIT $2
                    """,
                    contest_id,
                    Config.TOP_FINALISTS,
                )
                ids = [row["id"] for row in selected]

                await connection.execute(
                    """
                    UPDATE submissions
                    SET is_finalist = TRUE, final_score = ai_score,
                        updated_at = NOW()
                    WHERE id = ANY($1::bigint[])
                    """,
                    ids,
                )

                await self.audit.log(
                    actor_id,
                    "finalists.select",
                    "contest",
                    contest_id,
                    {
                        "selected": len(ids),
                        "unfinished": unfinished,
                        "allow_incomplete": allow_incomplete,
                    },
                    connection=connection,
                )
                return {"selected": len(ids), "unfinished": unfinished}

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    async def list_finalists(self, contest_id):
        return await self.db.fetch(
            """
            SELECT s.id, s.file_id, s.ai_score, s.final_score, s.final_rank,
                   s.created_at, u.artistic_name
            FROM submissions s
            JOIN users u ON u.telegram_id = s.user_id
            WHERE s.contest_id = $1 AND s.is_finalist = TRUE
              AND s.status = 'submitted'
            ORDER BY s.final_score DESC, s.created_at ASC, s.id ASC
            """,
            contest_id,
        )

    async def get_submission_detail(self, submission_id):
        return await self.db.fetchrow(
            """
            SELECT s.id, s.contest_id, s.file_id, s.status, s.is_finalist,
                   s.ai_score, s.final_score, s.final_rank,
                   s.ai_criteria_scores, s.ai_feedback, s.judge_notes,
                   s.model_version, s.judged_at,
                   u.artistic_name,
                   c.title AS contest_title, c.status AS contest_status
            FROM submissions s
            JOIN users u ON u.telegram_id = s.user_id
            JOIN contests c ON c.id = s.contest_id
            WHERE s.id = $1
            """,
            submission_id,
        )

    async def list_adjustments(self, submission_id, limit=3):
        return await self.db.fetch(
            """
            SELECT old_score, new_score, reason, created_at
            FROM score_adjustments
            WHERE submission_id = $1
            ORDER BY id DESC
            LIMIT $2
            """,
            submission_id,
            limit,
        )

    # ------------------------------------------------------------------
    # Score adjustment
    # ------------------------------------------------------------------

    async def adjust_score(self, submission_id, new_score, reason, actor_id):
        if not isinstance(new_score, Decimal) or not Decimal(0) <= new_score <= Decimal(100):
            raise ValueError("امتیاز باید بین ۰ تا ۱۰۰ باشد.")
        reason = (reason or "").strip()
        if not 5 <= len(reason) <= 500:
            raise ValueError("دلیل تغییر باید بین ۵ تا ۵۰۰ کاراکتر باشد.")

        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                owner = await connection.fetchrow(
                    "SELECT contest_id FROM submissions WHERE id = $1",
                    submission_id,
                )
                if not owner:
                    raise ValueError("اثر پیدا نشد.")
                contest_id = owner["contest_id"]

                # Lock order: contest, then submission (same as publishing).
                await self._lock_judging_contest(
                    connection, contest_id, check_running=False
                )
                submission = await connection.fetchrow(
                    """
                    SELECT id, status, is_finalist, final_score
                    FROM submissions WHERE id = $1 FOR UPDATE
                    """,
                    submission_id,
                )
                if not submission or submission["status"] != "submitted":
                    raise ValueError("اثر پیدا نشد.")
                if not submission["is_finalist"]:
                    raise ValueError("فقط امتیاز آثار برتر قابل اصلاح است.")

                old_score = submission["final_score"]
                if old_score is not None and old_score == new_score:
                    raise ValueError("امتیاز جدید با امتیاز فعلی یکسان است.")

                await connection.execute(
                    """
                    UPDATE submissions
                    SET final_score = $2, updated_at = NOW()
                    WHERE id = $1
                    """,
                    submission_id,
                    new_score,
                )

                cleared = await connection.fetchval(
                    """
                    WITH cleared AS (
                        UPDATE submissions SET final_rank = NULL
                        WHERE contest_id = $1 AND final_rank IS NOT NULL
                        RETURNING id
                    )
                    SELECT COUNT(*) FROM cleared
                    """,
                    contest_id,
                )

                await connection.execute(
                    """
                    INSERT INTO score_adjustments (
                        contest_id, submission_id, old_score, new_score,
                        reason, adjusted_by
                    )
                    VALUES ($1, $2, $3, $4, $5, $6)
                    """,
                    contest_id,
                    submission_id,
                    old_score,
                    new_score,
                    reason,
                    actor_id,
                )

                await self.audit.log(
                    actor_id,
                    "score.adjust",
                    "submission",
                    submission_id,
                    {
                        "contest_id": contest_id,
                        "old": old_score,
                        "new": new_score,
                        "reason": reason,
                        "ranks_cleared": cleared,
                    },
                    connection=connection,
                )
                return old_score, new_score, bool(cleared)

    # ------------------------------------------------------------------
    # Ranking
    # ------------------------------------------------------------------

    async def assign_ranks(self, contest_id, actor_id):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                await self._lock_judging_contest(connection, contest_id)

                rows = await connection.fetch(
                    """
                    SELECT id FROM submissions
                    WHERE contest_id = $1 AND is_finalist = TRUE
                      AND status = 'submitted'
                    ORDER BY final_score DESC, created_at ASC, id ASC
                    """,
                    contest_id,
                )
                if not rows:
                    raise ValueError("ابتدا آثار برتر را انتخاب کنید.")

                ids = [row["id"] for row in rows]
                ranks = list(range(1, len(ids) + 1))
                await connection.execute(
                    """
                    UPDATE submissions AS s
                    SET final_rank = v.new_rank, updated_at = NOW()
                    FROM unnest($1::bigint[], $2::int[]) AS v(id, new_rank)
                    WHERE s.id = v.id
                    """,
                    ids,
                    ranks,
                )

                await self.audit.log(
                    actor_id,
                    "finalists.rank",
                    "contest",
                    contest_id,
                    {"ranked": len(ids)},
                    connection=connection,
                )
                return len(ids)

    # ------------------------------------------------------------------
    # Publication
    # ------------------------------------------------------------------

    async def publish_results(self, contest_id, actor_id):
        async with self.db.pool.acquire() as connection:
            async with connection.transaction():
                await self._lock_judging_contest(connection, contest_id)

                finalists = await connection.fetchval(
                    """
                    SELECT COUNT(*) FROM submissions
                    WHERE contest_id = $1 AND is_finalist = TRUE
                      AND status = 'submitted'
                    """,
                    contest_id,
                )
                if not finalists:
                    raise ValueError("ابتدا آثار برتر را انتخاب کنید.")

                unranked = await connection.fetchval(
                    """
                    SELECT COUNT(*) FROM submissions
                    WHERE contest_id = $1 AND is_finalist = TRUE
                      AND status = 'submitted' AND final_rank IS NULL
                    """,
                    contest_id,
                )
                if unranked:
                    raise ValueError("ابتدا رتبه نهایی را تعیین کنید.")

                await connection.execute(
                    """
                    UPDATE submissions
                    SET final_score = COALESCE(final_score, ai_score),
                        judge_notes = COALESCE(judge_notes, ai_feedback->>'summary'),
                        updated_at = NOW()
                    WHERE contest_id = $1 AND status = 'submitted'
                    """,
                    contest_id,
                )

                contest = await connection.fetchrow(
                    """
                    UPDATE contests SET status = 'completed'
                    WHERE id = $1 AND status = 'judging'
                    RETURNING *
                    """,
                    contest_id,
                )

                # Same transaction: no awards without a published result.
                year = current_jalali_year()
                granted = await AwardsService.grant_for_contest(
                    connection, contest_id, year
                )

                participants = await connection.fetch(
                    """
                    SELECT s.id, s.user_id, s.file_id, s.final_score,
                           s.final_rank, s.judge_notes, u.artistic_name
                    FROM submissions s
                    JOIN users u ON u.telegram_id = s.user_id
                    WHERE s.contest_id = $1 AND s.status = 'submitted'
                    ORDER BY s.final_rank ASC NULLS LAST,
                             s.final_score DESC NULLS LAST, s.id ASC
                    """,
                    contest_id,
                )

                await self.audit.log(
                    actor_id,
                    "results.publish",
                    "contest",
                    contest_id,
                    {
                        "finalists": finalists,
                        "participants": len(participants),
                        "awards_granted": granted,
                        "year": year,
                    },
                    connection=connection,
                )
                return contest, participants