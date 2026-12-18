import os
from threading import Lock

from dotenv import load_dotenv
from psycopg_pool import ConnectionPool

load_dotenv()

_pool = None
_pool_lock = Lock()


def get_pool():
    global _pool

    if _pool is None:
        with _pool_lock:
            if _pool is None:
                database_url = os.getenv("DATABASE_URL")

                if not database_url:
                    raise RuntimeError("DATABASE_URL is not configured")

                _pool = ConnectionPool(
                    conninfo=database_url,
                    min_size=1,
                    max_size=5,
                    open=False,
                )
                _pool.open()
                _pool.wait()

    return _pool


def close_pool():
    global _pool

    if _pool is not None:
        _pool.close()
        _pool = None


def initialize_database():
    pool = get_pool()

    with pool.connection() as connection:
        connection.execute(
            "CREATE EXTENSION IF NOT EXISTS vector"
        )

        connection.execute("""
            CREATE TABLE IF NOT EXISTS incident_memories (
                id BIGSERIAL PRIMARY KEY,
                incident_id TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                severity TEXT NOT NULL,
                category TEXT,
                error_message TEXT,
                root_cause TEXT,
                resolution TEXT,
                embedding vector(384),
                metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_incident_memories_fts
            ON incident_memories
            USING GIN (
                to_tsvector(
                    'english',
                    COALESCE(title, '') || ' ' ||
                    COALESCE(description, '') || ' ' ||
                    COALESCE(error_message, '') || ' ' ||
                    COALESCE(root_cause, '') || ' ' ||
                    COALESCE(resolution, '')
                )
            )
        """)

        connection.commit()

    return {
        "status": "initialized",
        "table": "incident_memories",
        "embedding_dimensions": 384,
        "vector_extension": "enabled",
    }