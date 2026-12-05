from datetime import datetime

import jdatetime

from app.config import Config


# Points per final rank. Change them here only.
RANK_POINTS = {1: 10, 2: 7, 3: 5}
TOP_TEN_POINTS = 2       # ranks 4-10
FINALIST_POINTS = 1      # other finalists

PODIUM_TITLE_THRESHOLD = 5

AWARD_LABELS = {
    "rank_1": "🥇 رتبه اول",
    "rank_2": "🥈 رتبه دوم",
    "rank_3": "🥉 رتبه سوم",
    "top_10": "🏅 ده اثر برتر",
    "finalist": "🎖 آثار برتر",
}


def award_for_rank(rank):
    """Return (award_type, points) for a final rank."""
    if rank == 1:
        return "rank_1", RANK_POINTS[1]
    if rank == 2:
        return "rank_2", RANK_POINTS[2]
    if rank == 3:
        return "rank_3", RANK_POINTS[3]
    if rank <= 10:
        return "top_10", TOP_TEN_POINTS
    return "finalist", FINALIST_POINTS


def current_jalali_year(now=None):
    local = (now or datetime.now(Config.TIMEZONE)).astimezone(Config.TIMEZONE)
    return jdatetime.datetime.fromgregorian(
        datetime=local.replace(tzinfo=None)
    ).year


_RANKED = """
    WITH ranked AS (
        SELECT a.user_id, a.total_points, a.first_places, a.second_places,
               a.third_places, a.honorable_mentions, u.artistic_name,
               RANK() OVER (
                   ORDER BY a.total_points DESC, a.first_places DESC,
                            a.second_places DESC, a.third_places DESC
               ) AS pos
        FROM annual_scores a
        JOIN users u ON u.telegram_id = a.user_id
        WHERE a.year = $1 AND a.total_points > 0 AND NOT u.is_blocked
    )
"""


class AwardsService:
    def __init__(self, db):
        self.db = db

    @staticmethod
    async def grant_for_contest(connection, contest_id, year):
        """Create awards and bump annual scores for a contest's finalists.

        Idempotent: awards already granted are skipped, and annual scores are
        only increased by the awards created in this call.
        Returns the number of newly granted awards.
        """
        rows = await connection.fetch(
            """
            SELECT id, user_id, final_rank FROM submissions
            WHERE contest_id = $1 AND status = 'submitted'
              AND is_finalist = TRUE AND final_rank IS NOT NULL
            ORDER BY final_rank
            """,
            contest_id,
        )
        if not rows:
            return 0

        user_ids, submission_ids, types, points = [], [], [], []
        for row in rows:
            award_type, value = award_for_rank(row["final_rank"])
            user_ids.append(row["user_id"])
            submission_ids.append(row["id"])
            types.append(award_type)
            points.append(value)

        return await connection.fetchval(
            """
            WITH new_awards AS (
                INSERT INTO awards (
                    contest_id, user_id, submission_id, award_type, points
                )
                SELECT $1::bigint, v.user_id, v.submission_id,
                       v.award_type, v.points
                FROM unnest(
                    $2::bigint[], $3::bigint[], $4::text[], $5::int[]
                ) AS v(user_id, submission_id, award_type, points)
                ON CONFLICT (contest_id, submission_id)
                    WHERE submission_id IS NOT NULL
                DO NOTHING
                RETURNING user_id, award_type, points
            ),
            bumped AS (
                INSERT INTO annual_scores (
                    user_id, year, total_points, first_places,
                    second_places, third_places, honorable_mentions
                )
                SELECT user_id, $6::int,
                       SUM(points)::int,
                       COUNT(*) FILTER (WHERE award_type = 'rank_1')::int,
                       COUNT(*) FILTER (WHERE award_type = 'rank_2')::int,
                       COUNT(*) FILTER (WHERE award_type = 'rank_3')::int,
                       COUNT(*) FILTER (
                           WHERE award_type IN ('top_10', 'finalist'))::int
                FROM new_awards
                GROUP BY user_id
                ON CONFLICT (user_id, year) DO UPDATE SET
                    total_points = annual_scores.total_points
                                   + EXCLUDED.total_points,
                    first_places = annual_scores.first_places
                                   + EXCLUDED.first_places,
                    second_places = annual_scores.second_places
                                    + EXCLUDED.second_places,
                    third_places = annual_scores.third_places
                                   + EXCLUDED.third_places,
                    honorable_mentions = annual_scores.honorable_mentions
                                         + EXCLUDED.honorable_mentions
                RETURNING user_id
            )
            SELECT COUNT(*) FROM new_awards
            """,
            contest_id,
            user_ids,
            submission_ids,
            types,
            points,
            year,
        )

    async def list_contest_awards(self, contest_id):
        return await self.db.fetch(
            """
            SELECT a.award_type, a.points, a.submission_id, a.user_id,
                   u.artistic_name, s.final_rank
            FROM awards a
            JOIN users u ON u.telegram_id = a.user_id
            LEFT JOIN submissions s ON s.id = a.submission_id
            WHERE a.contest_id = $1
            ORDER BY s.final_rank ASC NULLS LAST, a.id ASC
            """,
            contest_id,
        )

    async def list_years(self):
        rows = await self.db.fetch(
            "SELECT DISTINCT year FROM annual_scores ORDER BY year"
        )
        return [row["year"] for row in rows]

    async def get_leaderboard(self, year, limit=15):
        return await self.db.fetch(
            _RANKED
            + """
            SELECT * FROM ranked
            ORDER BY pos, artistic_name
            LIMIT $2
            """,
            year,
            limit,
        )

    async def get_user_position(self, year, user_id):
        return await self.db.fetchrow(
            _RANKED
            + "SELECT pos, total_points FROM ranked WHERE user_id = $2",
            year,
            user_id,
        )

    async def get_titles(self, user_ids, current_year=None):
        """Honorary titles, computed on demand: {user_id: [title, ...]}."""
        year = current_year or current_jalali_year()
        ids = list(set(user_ids))
        titles = {user_id: [] for user_id in ids}
        if not ids:
            return titles

        champions = await self.db.fetch(
            """
            SELECT DISTINCT ON (a.year) a.year, a.user_id
            FROM annual_scores a
            JOIN users u ON u.telegram_id = a.user_id AND NOT u.is_blocked
            WHERE a.year < $1 AND a.total_points > 0
            ORDER BY a.year, a.total_points DESC, a.first_places DESC,
                     a.second_places DESC, a.third_places DESC, a.user_id
            """,
            year,
        )
        for row in champions:
            if row["user_id"] in titles:
                titles[row["user_id"]].append(f"🏆 قهرمان سال {row['year']}")

        podiums = await self.db.fetch(
            """
            SELECT user_id FROM awards
            WHERE user_id = ANY($1::bigint[])
              AND award_type IN ('rank_1', 'rank_2', 'rank_3')
            GROUP BY user_id
            HAVING COUNT(*) >= $2
            """,
            ids,
            PODIUM_TITLE_THRESHOLD,
        )
        for row in podiums:
            titles[row["user_id"]].append("🌟 چهره پرافتخار")

        debuts = await self.db.fetch(
            """
            SELECT user_id FROM awards
            WHERE user_id = ANY($1::bigint[])
            GROUP BY user_id
            HAVING COUNT(*) = 1
            """,
            ids,
        )
        for row in debuts:
            titles[row["user_id"]].append("✨ ستاره نوظهور")

        return titles