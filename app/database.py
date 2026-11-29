
import asyncpg
import logging

logger = logging.getLogger(__name__)


DATABASE_SCHEMA = """

CREATE TABLE IF NOT EXISTS users (

    telegram_id BIGINT PRIMARY KEY,
    username VARCHAR(255),
    first_name VARCHAR(255),
    last_name VARCHAR(255),
    artistic_name VARCHAR(255),
    full_name VARCHAR(255),
    age INTEGER,
    email VARCHAR(255),
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS contests (

    id BIGSERIAL PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    theme TEXT NOT NULL,
    description TEXT,
    rules TEXT,
    starts_at TIMESTAMPTZ NOT NULL,
    submissions_close_at TIMESTAMPTZ NOT NULL,
    judging_at TIMESTAMPTZ,
    results_at TIMESTAMPTZ,
    status VARCHAR(30) DEFAULT 'draft',
    created_at TIMESTAMPTZ DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS submissions (

    id BIGSERIAL PRIMARY KEY,

    contest_id BIGINT NOT NULL
        REFERENCES contests(id) ON DELETE CASCADE,

    user_id BIGINT NOT NULL
        REFERENCES users(telegram_id) ON DELETE CASCADE,

    file_id TEXT NOT NULL,

    file_unique_id TEXT NOT NULL,

    file_hash VARCHAR(128),

    ai_score NUMERIC(5,2),

    ai_feedback JSONB,

    final_score NUMERIC(5,2),

    final_rank INTEGER,

    is_finalist BOOLEAN DEFAULT FALSE,

    status VARCHAR(30) DEFAULT 'submitted',

    created_at TIMESTAMPTZ DEFAULT NOW(),

    UNIQUE(contest_id, file_unique_id)
);


-- Safe migrations for existing databases

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS perceptual_hash VARCHAR(128);

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS image_width INTEGER;

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS image_height INTEGER;

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();


CREATE TABLE IF NOT EXISTS awards (

    id BIGSERIAL PRIMARY KEY,

    contest_id BIGINT NOT NULL
        REFERENCES contests(id) ON DELETE CASCADE,

    user_id BIGINT NOT NULL
        REFERENCES users(telegram_id) ON DELETE CASCADE,

    submission_id BIGINT
        REFERENCES submissions(id) ON DELETE SET NULL,

    award_type VARCHAR(100) NOT NULL,

    points INTEGER DEFAULT 0,

    created_at TIMESTAMPTZ DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS annual_scores (

    id BIGSERIAL PRIMARY KEY,

    user_id BIGINT NOT NULL
        REFERENCES users(telegram_id) ON DELETE CASCADE,

    year INTEGER NOT NULL,

    total_points INTEGER DEFAULT 0,

    first_places INTEGER DEFAULT 0,

    second_places INTEGER DEFAULT 0,

    third_places INTEGER DEFAULT 0,

    honorable_mentions INTEGER DEFAULT 0,

    UNIQUE(user_id, year)
);


CREATE TABLE IF NOT EXISTS system_settings (

    setting_key VARCHAR(100) PRIMARY KEY,

    setting_value TEXT,

    updated_at TIMESTAMPTZ DEFAULT NOW()
);


CREATE INDEX IF NOT EXISTS idx_submissions_contest
ON submissions(contest_id);

CREATE INDEX IF NOT EXISTS idx_submissions_user
ON submissions(user_id);

CREATE INDEX IF NOT EXISTS idx_submissions_score
ON submissions(ai_score DESC);

CREATE INDEX IF NOT EXISTS idx_submissions_hash
ON submissions(contest_id, perceptual_hash);

CREATE INDEX IF NOT EXISTS idx_awards_user
ON awards(user_id);

CREATE INDEX IF NOT EXISTS idx_contests_status
ON contests(status);

"""


class Database:

    def __init__(self, database_url):

        self.database_url = database_url
        self.pool = None

    async def connect(self):

        logger.info("Connecting to PostgreSQL...")

        self.pool = await asyncpg.create_pool(
            dsn=self.database_url,
            min_size=1,
            max_size=10,
            command_timeout=30
        )

        await self.initialize()

        logger.info("Database ready.")

    async def initialize(self):

        async with self.pool.acquire() as connection:

            async with connection.transaction():

                await connection.execute(
                    DATABASE_SCHEMA
                )

        logger.info(
            "Database schema and migrations completed."
        )

    async def close(self):

        if self.pool:
            await self.pool.close()

    async def execute(self, query, *args):

        async with self.pool.acquire() as connection:
            return await connection.execute(query, *args)

    async def fetch(self, query, *args):

        async with self.pool.acquire() as connection:
            return await connection.fetch(query, *args)

    async def fetchrow(self, query, *args):

        async with self.pool.acquire() as connection:
            return await connection.fetchrow(query, *args)

    async def fetchval(self, query, *args):

        async with self.pool.acquire() as connection:
            return await connection.fetchval(query, *args)
