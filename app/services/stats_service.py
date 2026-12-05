class StatsService:
    """Read-only reporting queries for the admin panel."""

    def __init__(self, db):
        self.db = db

    async def overview(self):
        users = await self.db.fetchrow(
            """
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (
                       WHERE created_at >= NOW() - INTERVAL '7 days') AS week,
                   COUNT(*) FILTER (
                       WHERE created_at >= NOW() - INTERVAL '30 days') AS month,
                   COUNT(*) FILTER (
                       WHERE artistic_name IS NOT NULL AND full_name IS NOT NULL
                         AND age IS NOT NULL AND email IS NOT NULL) AS complete,
                   COUNT(*) FILTER (WHERE is_blocked) AS blocked
            FROM users
            """
        )
        contest_rows = await self.db.fetch(
            "SELECT status, COUNT(*) AS total FROM contests GROUP BY status"
        )
        submissions = await self.db.fetchrow(
            """
            SELECT COUNT(*) FILTER (WHERE status != 'deleted') AS total,
                   COUNT(*) FILTER (
                       WHERE status != 'deleted'
                         AND created_at >= NOW() - INTERVAL '7 days') AS week,
                   COUNT(*) FILTER (WHERE status = 'disqualified') AS disqualified,
                   COUNT(DISTINCT user_id) FILTER (
                       WHERE status != 'deleted') AS participants
            FROM submissions
            """
        )
        judging = await self.db.fetchrow(
            """
            SELECT COUNT(*) FILTER (WHERE judging_status = 'done') AS done,
                   COUNT(*) FILTER (WHERE judging_status = 'failed') AS failed
            FROM submissions
            WHERE status = 'submitted'
            """
        )
        reports = await self.db.fetchrow(
            """
            SELECT COUNT(*) FILTER (WHERE status = 'open') AS open,
                   COUNT(*) AS total
            FROM violation_reports
            """
        )

        by_status = {row["status"]: row["total"] for row in contest_rows}
        return {
            "users": users,
            "contests": by_status,
            "contests_total": sum(by_status.values()),
            "submissions": submissions,
            "judging": judging,
            "reports": reports,
        }

    async def contest_report(self, contest_id):
        contest = await self.db.fetchrow(
            "SELECT id, title, status FROM contests WHERE id = $1", contest_id
        )
        if not contest:
            return None

        row = await self.db.fetchrow(
            """
            SELECT
                (SELECT COUNT(*) FROM registrations
                 WHERE contest_id = $1 AND status = 'active') AS registrations,
                (SELECT COUNT(*) FROM violation_reports
                 WHERE contest_id = $1) AS reports,
                (SELECT COUNT(*) FROM score_adjustments
                 WHERE contest_id = $1) AS adjustments,
                COUNT(*) FILTER (WHERE status != 'deleted') AS submissions,
                COUNT(*) FILTER (WHERE status = 'submitted') AS valid,
                COUNT(*) FILTER (WHERE status = 'disqualified') AS disqualified,
                COUNT(DISTINCT user_id) FILTER (
                    WHERE status = 'submitted') AS participants,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done') AS judged,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'failed') AS failed,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND is_finalist) AS finalists,
                AVG(ai_score) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done') AS avg_score,
                MAX(ai_score) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done') AS max_score,
                MIN(ai_score) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done') AS min_score,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done'
                      AND ai_score < 60) AS b1,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done'
                      AND ai_score >= 60 AND ai_score < 70) AS b2,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done'
                      AND ai_score >= 70 AND ai_score < 80) AS b3,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done'
                      AND ai_score >= 80 AND ai_score < 90) AS b4,
                COUNT(*) FILTER (
                    WHERE status = 'submitted' AND judging_status = 'done'
                      AND ai_score >= 90) AS b5
            FROM submissions
            WHERE contest_id = $1
            """,
            contest_id,
        )
        report = dict(row)
        report["contest"] = contest
        return report