
import os
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

# Project root: D:\KATMarket
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Load existing Discord settings first.
load_dotenv(PROJECT_ROOT / ".env")

# Load Neon settings without overwriting existing environment values.
load_dotenv(PROJECT_ROOT / ".env.neon", override=False)

_pool: asyncpg.Pool | None = None


async def initialize_database() -> None:
    """Connect to Neon PostgreSQL and initialise the connection pool."""
    global _pool

    if _pool is not None:
        return

    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is missing. Check your .env.neon file."
        )

    try:
        _pool = await asyncpg.create_pool(
            dsn=database_url,
            min_size=1,
            max_size=5,
            command_timeout=30,
        )

        # Verify the connection.
        async with _pool.acquire() as connection:
            await connection.fetchval("SELECT 1")

        print("[KAT] Connected to Neon PostgreSQL successfully.")

    except Exception as exc:
        if _pool is not None:
            await _pool.close()
            _pool = None

        raise RuntimeError(
            f"Neon database connection failed: {type(exc).__name__}"
        ) from exc


def get_pool() -> asyncpg.Pool:
    """Return the active PostgreSQL connection pool."""
    if _pool is None:
        raise RuntimeError(
            "Database is not connected. Initialise it first."
        )

    return _pool


async def close_database() -> None:
    """Close the PostgreSQL connection pool cleanly."""
    global _pool

    if _pool is not None:
        await _pool.close()
        _pool = None
        print("[KAT] Neon database connection closed.")
