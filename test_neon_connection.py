
import asyncio

from kat_market.database.connection import (
    initialize_database,
    get_pool,
    close_database,
)


async def main():
    try:
        print("[TEST] Connecting to Neon...")

        await initialize_database()

        pool = get_pool()

        async with pool.acquire() as connection:
            result = await connection.fetchrow("""
                SELECT
                    current_database() AS database_name,
                    current_schema() AS schema_name,
                    current_setting('server_version') AS postgres_version,
                    (
                        SELECT COUNT(*)
                        FROM information_schema.tables
                        WHERE table_schema = 'public'
                          AND table_type = 'BASE TABLE'
                    ) AS table_count
            """)

        print("\n[TEST] CONNECTION SUCCESSFUL")
        print(f"Database: {result['database_name']}")
        print(f"Schema: {result['schema_name']}")
        print(f"PostgreSQL: {result['postgres_version']}")
        print(f"Tables: {result['table_count']}")

    except Exception as error:
        print(f"\n[TEST] FAILED: {type(error).__name__}")
        raise

    finally:
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
