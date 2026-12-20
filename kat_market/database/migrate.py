"""Apply versioned SQL migrations from the project ``migrations`` folder.

Run once before starting the bot with the staff approval system:

    python -m kat_market.database.migrate

Each ``*.sql`` file is applied at most once, inside its own transaction,
and recorded in ``schema_migrations``. Connection details come from the
existing ``.env`` / ``.env.neon`` files and are never printed.
"""

import asyncio
import os
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PROJECT_ROOT / ".env.neon", override=False)


async def apply_migrations() -> list[str]:
    """Apply every pending migration. Returns the versions applied now."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is missing. Check your .env.neon file."
        )

    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migration_files:
        raise RuntimeError(f"No migration files found in {MIGRATIONS_DIR}")

    connection = await asyncpg.connect(dsn=database_url, timeout=30)
    applied_now: list[str] = []
    try:
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR(255) PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        already_applied = {
            row["version"]
            for row in await connection.fetch(
                "SELECT version FROM schema_migrations"
            )
        }

        for migration_file in migration_files:
            version = migration_file.name
            if version in already_applied:
                print(f"[KAT] Migration already applied: {version}")
                continue

            sql = migration_file.read_text(encoding="utf-8")
            # The migration file manages its own BEGIN/COMMIT so it can
            # also be pasted into the Neon SQL editor as-is. Strip those
            # two statements and let asyncpg own the transaction here so
            # the schema_migrations record commits with the migration.
            statements = [
                line
                for line in sql.splitlines()
                if line.strip().upper() not in {"BEGIN;", "COMMIT;"}
            ]
            print(f"[KAT] Applying migration: {version}")
            async with connection.transaction():
                await connection.execute("\n".join(statements))
                await connection.execute(
                    "INSERT INTO schema_migrations (version) VALUES ($1)",
                    version,
                )
            applied_now.append(version)
            print(f"[KAT] Migration applied: {version}")
    finally:
        await connection.close()

    return applied_now


async def main() -> None:
    applied = await apply_migrations()
    if applied:
        print(f"[KAT] Done. Applied {len(applied)} migration(s).")
    else:
        print("[KAT] Database is already up to date.")


if __name__ == "__main__":
    asyncio.run(main())
