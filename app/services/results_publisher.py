import asyncio
import logging
from collections import defaultdict

from app.config import Config


logger = logging.getLogger(__name__)

MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def _clip(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


class ResultsPublisher:
    """Sends the result announcements (group + private messages)."""

    def __init__(self, bot):
        self.bot = bot

    async def announce(self, contest, participants):
        stats = {"group": False, "sent": 0, "failed": 0}
        await self._announce_group(contest, participants, stats)
        await self._notify_participants(contest, participants, stats)
        return stats

    async def _announce_group(self, contest, participants, stats):
        if Config.CHAT_GROUP_ID is None:
            return
        top = [p for p in participants if p["final_rank"] and p["final_rank"] <= 3]
        if not top:
            return

        lines = [f"🏁 نتایج مسابقه «{contest['title']}» اعلام شد!", ""]
        for item in top:
            medal = MEDALS.get(item["final_rank"], "🏅")
            lines.append(
                f"{medal} رتبه {item['final_rank']}: {item['artistic_name']} — امتیاز {item['final_score']}"
            )
        lines += ["", "به همه شرکت‌کنندگان تبریک می‌گوییم 🌟"]

        try:
            await self.bot.send_message(
                chat_id=Config.CHAT_GROUP_ID, text="\n".join(lines)
            )
            stats["group"] = True
        except Exception:
            logger.exception("Could not announce results in the group")
            return

        for item in top:
            try:
                await self.bot.send_photo(
                    chat_id=Config.CHAT_GROUP_ID,
                    photo=item["file_id"],
                    caption=(
                        f"{MEDALS.get(item['final_rank'], '🏅')} رتبه {item['final_rank']} — "
                        f"{item['artistic_name']}"
                    ),
                )
            except Exception:
                logger.exception("Could not send winner photo to the group")
            await asyncio.sleep(0.2)

    async def _notify_participants(self, contest, participants, stats):
        by_user = defaultdict(list)
        for item in participants:
            by_user[item["user_id"]].append(item)

        for user_id, works in by_user.items():
            lines = [f"🏁 نتایج مسابقه «{contest['title']}» اعلام شد.", ""]
            for work in works:
                score = work["final_score"] if work["final_score"] is not None else "—"
                if work["final_rank"]:
                    place = f"رتبه {work['final_rank']}"
                else:
                    place = "خارج از آثار برتر"
                lines.append(f"🖼 اثر {work['id']}: امتیاز {score} | {place}")
                if work["judge_notes"]:
                    lines.append(f"📝 {_clip(work['judge_notes'], 300)}")
            lines += ["", "جزئیات در «آرشیو شخصی» قابل مشاهده است. 🙏"]

            try:
                await self.bot.send_message(chat_id=user_id, text="\n".join(lines))
                stats["sent"] += 1
            except Exception as error:
                stats["failed"] += 1
                logger.info("Result DM failed for %s: %s", user_id, type(error).__name__)
            await asyncio.sleep(0.05)