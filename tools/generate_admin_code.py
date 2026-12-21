"""Protected backend setup: generate/rotate owner admin code.

Run only on the server/host console (never public):
    python tools/generate_admin_code.py
Prints the code once. Only its hash is stored. Requires
KAT_OWNER_DISCORD_ID and DATABASE_URL in environment.
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))


async def main():
    if not os.getenv("KAT_OWNER_DISCORD_ID"):
        raise SystemExit(
            "Set KAT_OWNER_DISCORD_ID in environment first.")
    from kat_market.database.connection import (
        close_database, get_pool, initialize_database)
    from kat_market.services import owner_auth
    await initialize_database()
    code = await owner_auth.generate_access_code(get_pool())
    print("Owner admin access code (shown once, store safely):")
    print(code)
    await close_database()


if __name__ == "__main__":
    asyncio.run(main())
