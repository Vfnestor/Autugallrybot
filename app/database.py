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
    status VARCHAR(30) DEFAULT 'scheduled',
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

    created_at TIMESTAMPTZ DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS registrations (

    id BIGSERIAL PRIMARY KEY,

    contest_id BIGINT NOT NULL
        REFERENCES contests(id) ON DELETE CASCADE,

    user_id BIGINT NOT NULL
        REFERENCES users(telegram_id) ON DELETE CASCADE,

    status VARCHAR(30) NOT NULL DEFAULT 'active',

    created_at TIMESTAMPTZ DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS audit_log (

    id BIGSERIAL PRIMARY KEY,

    actor_id BIGINT NOT NULL,

    action VARCHAR(100) NOT NULL,

    entity_type VARCHAR(50),

    entity_id BIGINT,

    details JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS judging_runs (

    id BIGSERIAL PRIMARY KEY,

    contest_id BIGINT NOT NULL
        REFERENCES contests(id) ON DELETE CASCADE,

    started_by BIGINT NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'completed', 'partial', 'interrupted', 'failed')),

    total INTEGER NOT NULL DEFAULT 0,

    succeeded INTEGER NOT NULL DEFAULT 0,

    failed INTEGER NOT NULL DEFAULT 0,

    note TEXT,

    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    heartbeat_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    finished_at TIMESTAMPTZ
);


CREATE TABLE IF NOT EXISTS violation_reports (

    id BIGSERIAL PRIMARY KEY,

    source VARCHAR(20) NOT NULL
        CHECK (source IN ('auto', 'admin', 'user')),

    kind VARCHAR(30) NOT NULL,

    user_id BIGINT NOT NULL
        REFERENCES users(telegram_id) ON DELETE CASCADE,

    contest_id BIGINT
        REFERENCES contests(id) ON DELETE SET NULL,

    file_id TEXT,

    related_submission_id BIGINT
        REFERENCES submissions(id) ON DELETE SET NULL,

    reporter_id BIGINT,

    details TEXT,

    occurrences INTEGER NOT NULL DEFAULT 1,

    status VARCHAR(20) NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'dismissed', 'actioned')),

    resolution TEXT,

    resolved_by BIGINT,

    resolved_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


CREATE TABLE IF NOT EXISTS scheduled_jobs (

    id BIGSERIAL PRIMARY KEY,

    job_type VARCHAR(50) NOT NULL,

    contest_id BIGINT NOT NULL
        REFERENCES contests(id) ON DELETE CASCADE,

    planned_at TIMESTAMPTZ NOT NULL,

    run_at TIMESTAMPTZ NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'done', 'failed',
                          'skipped', 'cancelled', 'disabled')),

    attempts INTEGER NOT NULL DEFAULT 0,

    max_attempts INTEGER NOT NULL DEFAULT 3,

    locked_by VARCHAR(100),

    started_at TIMESTAMPTZ,

    heartbeat_at TIMESTAMPTZ,

    finished_at TIMESTAMPTZ,

    result TEXT,

    last_error TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    UNIQUE (contest_id, job_type)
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

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS judge_notes TEXT;

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS ai_criteria_scores JSONB;

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS model_version VARCHAR(100);

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS judged_at TIMESTAMPTZ;

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS judging_status VARCHAR(20) NOT NULL DEFAULT 'pending';

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS judging_attempts INTEGER NOT NULL DEFAULT 0;

ALTER TABLE submissions
ADD COLUMN IF NOT EXISTS judging_error TEXT;

ALTER TABLE submissions
DROP CONSTRAINT IF EXISTS chk_submissions_judging_status;

ALTER TABLE submissions
ADD CONSTRAINT chk_submissions_judging_status
CHECK (judging_status IN ('pending', 'processing', 'done', 'failed'));

ALTER TABLE users
ADD COLUMN IF NOT EXISTS is_blocked BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE users
ADD COLUMN IF NOT EXISTS blocked_reason TEXT;

ALTER TABLE users
ADD COLUMN IF NOT EXISTS blocked_at TIMESTAMPTZ;

ALTER TABLE users
ADD COLUMN IF NOT EXISTS blocked_by BIGINT;

-- The old table-level UNIQUE counted deleted rows too, so re-sending a
-- deleted photo failed. Replace it with a partial unique index.
ALTER TABLE submissions
DROP CONSTRAINT IF EXISTS submissions_contest_id_file_unique_id_key;

CREATE UNIQUE INDEX IF NOT EXISTS uq_submissions_active_file
ON submissions(contest_id, file_unique_id)
WHERE status != 'deleted';

-- Contest status values
UPDATE contests SET status = 'scheduled' WHERE status = 'draft';

ALTER TABLE contests
ALTER COLUMN status SET DEFAULT 'scheduled';

ALTER TABLE contests
DROP CONSTRAINT IF EXISTS chk_contests_status;

ALTER TABLE contests
ADD CONSTRAINT chk_contests_status
CHECK (status IN ('scheduled', 'active', 'judging', 'completed', 'cancelled'));

CREATE UNIQUE INDEX IF NOT EXISTS uq_registrations_active
ON registrations(contest_id, user_id)
WHERE status = 'active';

-- Only one running judging run per contest.
CREATE UNIQUE INDEX IF NOT EXISTS uq_judging_runs_running
ON judging_runs(contest_id)
WHERE status = 'running';

-- One open automatic report per user/contest/kind (repeats bump a counter).
CREATE UNIQUE INDEX IF NOT EXISTS uq_violation_auto_open
ON violation_reports(user_id, contest_id, kind)
WHERE source = 'auto' AND status = 'open';


CREATE TABLE IF NOT EXISTS score_adjustments (

    id BIGSERIAL PRIMARY KEY,

    contest_id BIGINT NOT NULL
        REFERENCES contests(id) ON DELETE CASCADE,

    submission_id BIGINT NOT NULL
        REFERENCES submissions(id) ON DELETE CASCADE,

    old_score NUMERIC(5,2),

    new_score NUMERIC(5,2) NOT NULL,

    reason TEXT NOT NULL,

    adjusted_by BIGINT NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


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

-- One award per submission per contest (makes granting idempotent).
CREATE UNIQUE INDEX IF NOT EXISTS uq_awards_contest_submission
ON awards(contest_id, submission_id)
WHERE submission_id IS NOT NULL;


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

CREATE INDEX IF NOT EXISTS idx_submissions_judging
ON submissions(contest_id, judging_status);

CREATE INDEX IF NOT EXISTS idx_score_adjustments_contest
ON score_adjustments(contest_id);

CREATE INDEX IF NOT EXISTS idx_score_adjustments_submission
ON score_adjustments(submission_id);

CREATE INDEX IF NOT EXISTS idx_violation_status
ON violation_reports(status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_violation_user
ON violation_reports(user_id);

CREATE INDEX IF NOT EXISTS idx_users_blocked
ON users(is_blocked)
WHERE is_blocked = TRUE;

CREATE INDEX IF NOT EXISTS idx_scheduled_jobs_due
ON scheduled_jobs(run_at)
WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_scheduled_jobs_status
ON scheduled_jobs(status);

CREATE INDEX IF NOT EXISTS idx_awards_user
ON awards(user_id);

CREATE INDEX IF NOT EXISTS idx_awards_contest
ON awards(contest_id);

CREATE INDEX IF NOT EXISTS idx_annual_scores_year
ON annual_scores(year, total_points DESC);

CREATE INDEX IF NOT EXISTS idx_contests_status
ON contests(status);

CREATE INDEX IF NOT EXISTS idx_audit_log_entity
ON audit_log(entity_type, entity_id);

CREATE INDEX IF NOT EXISTS idx_audit_log_created
ON audit_log(created_at DESC);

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