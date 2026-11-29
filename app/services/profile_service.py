
from datetime import datetime, timezone


class ProfileService:

    def __init__(self, db):
        self.db = db

    async def get_profile(self, telegram_id):

        return await self.db.fetchrow(
            """
            SELECT
                telegram_id,
                username,
                first_name,
                last_name,
                artistic_name,
                full_name,
                age,
                email,
                is_active,
                created_at,
                updated_at
            FROM users
            WHERE telegram_id = $1
            """,
            telegram_id
        )

    async def is_profile_complete(self, telegram_id):

        profile = await self.get_profile(telegram_id)

        if not profile:
            return False

        return all([
            profile["artistic_name"],
            profile["full_name"],
            profile["age"],
            profile["email"]
        ])

    async def save_profile(
        self,
        telegram_id,
        artistic_name,
        full_name,
        age,
        email
    ):

        if not 13 <= age <= 120:
            raise ValueError("Invalid age")

        artistic_name = artistic_name.strip()
        full_name = full_name.strip()
        email = email.strip().lower()

        if not artistic_name or not full_name:
            raise ValueError("Name fields cannot be empty")

        return await self.db.execute(
            """
            UPDATE users
            SET
                artistic_name = $2,
                full_name = $3,
                age = $4,
                email = $5,
                updated_at = NOW()
            WHERE telegram_id = $1
            """,
            telegram_id,
            artistic_name,
            full_name,
            age,
            email
        )

    async def create_or_update_user(self, user):

        return await self.db.execute(
            """
            INSERT INTO users (
                telegram_id,
                username,
                first_name,
                last_name
            )
            VALUES ($1, $2, $3, $4)

            ON CONFLICT (telegram_id)
            DO UPDATE SET
                username = EXCLUDED.username,
                first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name,
                updated_at = NOW()
            """,
            user.id,
            user.username,
            user.first_name,
            user.last_name
        )

    @staticmethod
    def format_profile(profile):

        if not profile:
            return "پروفایلی برای شما ثبت نشده است."

        artistic_name = profile["artistic_name"] or "ثبت نشده"
        full_name = profile["full_name"] or "ثبت نشده"
        age = profile["age"] or "ثبت نشده"
        email = profile["email"] or "ثبت نشده"

        username = (
            f"@{profile['username']}"
            if profile["username"]
            else "ندارد"
        )

        created_at = profile["created_at"]

        if created_at:
            created_at = created_at.strftime("%Y/%m/%d")
        else:
            created_at = "نامشخص"

        return f"""
👤 پروفایل اختصاصی عکاس

🎨 نام هنری: {artistic_name}

📝 نام و نام خانوادگی: {full_name}

🎂 سن: {age}

📧 ایمیل: {email}

🆔 شناسه تلگرام: {profile['telegram_id']}

🔗 نام کاربری: {username}

📅 تاریخ عضویت: {created_at}
"""
