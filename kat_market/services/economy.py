"""KAT Coins economy (Milestone F).

Immutable ledger + idempotency keys + row locks: no negative
balances, no double spending, no duplicate rewards. Coin purchase
pricing and cash withdrawal stay gated/inactive.
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.economy")
DAILY_BASE = 100
DAILY_STREAK_BONUS = 10
DAILY_STREAK_CAP = 10
TRANSFER_DAILY_LIMIT = 100000


async def _ensure_wallet(connection, guild_id, user_id):
    await connection.execute(
        """
        INSERT INTO coin_wallets (guild_id, discord_user_id)
        VALUES ($1,$2) ON CONFLICT DO NOTHING
        """, str(guild_id), str(user_id))


async def get_wallet(pool, *, guild_id: int, user_discord_id: int):
    async with pool.acquire() as connection:
        await _ensure_wallet(connection, guild_id, user_discord_id)
        row = await connection.fetchrow(
            "SELECT * FROM coin_wallets "
            "WHERE guild_id=$1 AND discord_user_id=$2",
            str(guild_id), str(user_discord_id))
    return dict(row)


async def _apply(connection, *, guild_id, user_id, amount, entry_type,
                 idempotency_key, counterparty=None, note=None,
                 actor=None):
    """Apply one ledger entry inside caller's transaction."""
    existing = await connection.fetchrow(
        "SELECT * FROM coin_ledger WHERE guild_id=$1 "
        "AND idempotency_key=$2",
        str(guild_id), idempotency_key)
    if existing is not None:
        return dict(existing), False
    await _ensure_wallet(connection, guild_id, user_id)
    wallet = await connection.fetchrow(
        "SELECT * FROM coin_wallets WHERE guild_id=$1 "
        "AND discord_user_id=$2 FOR UPDATE",
        str(guild_id), str(user_id))
    if wallet["is_frozen"] and entry_type not in (
            "ADMIN_GRANT", "REFUND"):
        raise ValueError("Wallet is frozen. Contact staff.")
    new_balance = int(wallet["balance"]) + int(amount)
    if new_balance < 0:
        raise ValueError("Insufficient KAT Coins.")
    await connection.execute(
        "UPDATE coin_wallets SET balance=$3, updated_at=NOW() "
        "WHERE guild_id=$1 AND discord_user_id=$2",
        str(guild_id), str(user_id), new_balance)
    row = await connection.fetchrow(
        """
        INSERT INTO coin_ledger (
            guild_id, discord_user_id, amount, balance_after,
            entry_type, counterparty_discord_id, idempotency_key,
            note, created_by_discord_id
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) RETURNING *
        """,
        str(guild_id), str(user_id), int(amount), new_balance,
        entry_type, str(counterparty) if counterparty else None,
        idempotency_key, note, str(actor) if actor else None)
    return dict(row), True


async def credit(pool, *, guild_id, user_discord_id, amount,
                 entry_type, idempotency_key, note=None, actor=None):
    if amount <= 0:
        raise ValueError("Amount must be positive.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row, applied = await _apply(
                connection, guild_id=guild_id, user_id=user_discord_id,
                amount=amount, entry_type=entry_type,
                idempotency_key=idempotency_key, note=note, actor=actor)
    return row, applied


async def transfer(pool, *, guild_id, sender_id, receiver_id, amount,
                   idempotency_key):
    if amount <= 0:
        raise ValueError("Amount must be positive.")
    if int(sender_id) == int(receiver_id):
        raise ValueError("You cannot transfer coins to yourself.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            existing = await connection.fetchval(
                "SELECT id FROM coin_ledger WHERE guild_id=$1 "
                "AND idempotency_key=$2",
                str(guild_id), idempotency_key + ":out")
            if existing is not None:
                raise ValueError("This transfer was already processed.")
            sent_today = await connection.fetchval(
                """
                SELECT COALESCE(SUM(-amount),0) FROM coin_ledger
                WHERE guild_id=$1 AND discord_user_id=$2
                  AND entry_type='TRANSFER_OUT'
                  AND created_at >= CURRENT_DATE
                """, str(guild_id), str(sender_id))
            if int(sent_today or 0) + amount > TRANSFER_DAILY_LIMIT:
                raise ValueError(
                    f"Daily transfer limit is "
                    f"{TRANSFER_DAILY_LIMIT:,} coins.")
            # Lock both wallets in stable order to avoid deadlocks.
            for user_id in sorted([int(sender_id), int(receiver_id)]):
                await _ensure_wallet(connection, guild_id, user_id)
                await connection.fetchrow(
                    "SELECT * FROM coin_wallets WHERE guild_id=$1 "
                    "AND discord_user_id=$2 FOR UPDATE",
                    str(guild_id), str(user_id))
            await _apply(
                connection, guild_id=guild_id, user_id=sender_id,
                amount=-amount, entry_type="TRANSFER_OUT",
                idempotency_key=idempotency_key + ":out",
                counterparty=receiver_id)
            row, _ = await _apply(
                connection, guild_id=guild_id, user_id=receiver_id,
                amount=amount, entry_type="TRANSFER_IN",
                idempotency_key=idempotency_key + ":in",
                counterparty=sender_id)
    return row


async def claim_daily(pool, *, guild_id, user_discord_id):
    """Daily reward with streak; duplicate claim same day blocked."""
    now = datetime.now(timezone.utc)
    async with pool.acquire() as connection:
        async with connection.transaction():
            await _ensure_wallet(connection, guild_id, user_discord_id)
            wallet = await connection.fetchrow(
                "SELECT * FROM coin_wallets WHERE guild_id=$1 "
                "AND discord_user_id=$2 FOR UPDATE",
                str(guild_id), str(user_discord_id))
            last = wallet["last_daily_at"]
            if last is not None and last.date() == now.date():
                raise ValueError(
                    "Daily reward already claimed. Come back tomorrow!")
            streak = int(wallet["daily_streak"] or 0)
            if last is not None and last.date() == (
                    now - timedelta(days=1)).date():
                streak += 1
            else:
                streak = 1
            amount = DAILY_BASE + DAILY_STREAK_BONUS * min(
                streak - 1, DAILY_STREAK_CAP)
            await connection.execute(
                "UPDATE coin_wallets SET daily_streak=$3, "
                "last_daily_at=NOW(), xp=xp+10, updated_at=NOW() "
                "WHERE guild_id=$1 AND discord_user_id=$2",
                str(guild_id), str(user_discord_id), streak)
            row, applied = await _apply(
                connection, guild_id=guild_id, user_id=user_discord_id,
                amount=amount, entry_type="DAILY",
                idempotency_key=(
                    f"daily:{user_discord_id}:{now.date().isoformat()}"),
                note=f"Daily reward, streak {streak}")
    return {"amount": amount, "streak": streak, "ledger": row}


async def admin_adjust(pool, *, guild_id, user_discord_id, amount,
                       staff_discord_id, reason, refund=False):
    if amount == 0:
        raise ValueError("Amount cannot be zero.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row, _ = await _apply(
                connection, guild_id=guild_id, user_id=user_discord_id,
                amount=amount,
                entry_type="REFUND" if refund else "ADMIN_GRANT",
                idempotency_key=(
                    f"admin:{staff_discord_id}:"
                    f"{secrets.token_hex(8)}"),
                note=reason, actor=staff_discord_id)
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key="COIN_ADMIN_ADJUST",
                target_type="COIN_WALLET",
                target_id=user_discord_id, reason=reason,
                details={"amount": amount})
    return row


async def set_frozen(pool, *, guild_id, user_discord_id, frozen,
                     staff_discord_id, reason):
    async with pool.acquire() as connection:
        async with connection.transaction():
            await _ensure_wallet(connection, guild_id, user_discord_id)
            row = await connection.fetchrow(
                "UPDATE coin_wallets SET is_frozen=$3, updated_at=NOW() "
                "WHERE guild_id=$1 AND discord_user_id=$2 RETURNING *",
                str(guild_id), str(user_discord_id), frozen)
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key="COIN_WALLET_FROZEN" if frozen
                else "COIN_WALLET_UNFROZEN",
                target_type="COIN_WALLET",
                target_id=user_discord_id, reason=reason, details={})
    return dict(row)


async def ledger_history(pool, *, guild_id, user_discord_id,
                         limit=15):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT * FROM coin_ledger WHERE guild_id=$1 "
            "AND discord_user_id=$2 ORDER BY id DESC LIMIT $3",
            str(guild_id), str(user_discord_id), limit)
    return [dict(r) for r in rows]


async def create_redeem_code(pool, *, guild_id, amount,
                             staff_discord_id, max_uses=1):
    if amount <= 0:
        raise ValueError("Amount must be positive.")
    code = "KAT-" + secrets.token_hex(4).upper()
    async with pool.acquire() as connection:
        await connection.execute(
            """
            INSERT INTO redeem_codes (
                code, guild_id, amount, max_uses,
                created_by_discord_id
            ) VALUES ($1,$2,$3,$4,$5)
            """, code, str(guild_id), amount, max_uses,
            str(staff_discord_id))
    return code


async def redeem_code(pool, *, guild_id, user_discord_id, code):
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                "SELECT * FROM redeem_codes WHERE code=$1 "
                "AND guild_id=$2 FOR UPDATE",
                code.strip().upper(), str(guild_id))
            if row is None:
                raise ValueError("Invalid redeem code.")
            if row["expires_at"] is not None and row[
                    "expires_at"] <= datetime.now(timezone.utc):
                raise ValueError("This code has expired.")
            if int(row["uses"]) >= int(row["max_uses"]):
                raise ValueError("This code has been fully redeemed.")
            try:
                await connection.execute(
                    "INSERT INTO redeem_code_uses "
                    "(code, discord_user_id) VALUES ($1,$2)",
                    row["code"], str(user_discord_id))
            except Exception as error:
                raise ValueError(
                    "You already redeemed this code.") from error
            await connection.execute(
                "UPDATE redeem_codes SET uses=uses+1 WHERE code=$1",
                row["code"])
            ledger, _ = await _apply(
                connection, guild_id=guild_id, user_id=user_discord_id,
                amount=int(row["amount"]), entry_type="REDEEM",
                idempotency_key=(
                    f"redeem:{row['code']}:{user_discord_id}"))
    return ledger


async def list_shop(pool, *, guild_id):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT * FROM shop_items WHERE (guild_id IS NULL "
            "OR guild_id=$1) AND status='ACTIVE' "
            "ORDER BY price_coins",
            str(guild_id))
    return [dict(r) for r in rows]


async def add_shop_item(pool, *, guild_id, name, price_coins,
                        description=None, item_type="ITEM"):
    if price_coins <= 0:
        raise ValueError("Price must be positive.")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO shop_items (
                guild_id, name, description, price_coins, item_type
            ) VALUES ($1,$2,$3,$4,$5) RETURNING *
            """, str(guild_id), name, description, price_coins,
            item_type)
    return dict(row)


async def buy_shop_item(pool, *, guild_id, user_discord_id, item_id,
                        idempotency_key):
    async with pool.acquire() as connection:
        async with connection.transaction():
            item = await connection.fetchrow(
                "SELECT * FROM shop_items WHERE id=$1 AND "
                "(guild_id IS NULL OR guild_id=$2) "
                "AND status='ACTIVE'", item_id, str(guild_id))
            if item is None:
                raise ValueError("Shop item not found.")
            ledger, applied = await _apply(
                connection, guild_id=guild_id, user_id=user_discord_id,
                amount=-int(item["price_coins"]),
                entry_type="SHOP_PURCHASE",
                idempotency_key=idempotency_key,
                note=f"Bought {item['name']}")
            if applied:
                await connection.execute(
                    """
                    INSERT INTO user_inventory (
                        guild_id, discord_user_id, shop_item_id,
                        item_name
                    ) VALUES ($1,$2,$3,$4)
                    """, str(guild_id), str(user_discord_id),
                    item["id"], item["name"])
    return ledger


async def inventory(pool, *, guild_id, user_discord_id):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT * FROM user_inventory WHERE guild_id=$1 "
            "AND discord_user_id=$2 ORDER BY acquired_at DESC",
            str(guild_id), str(user_discord_id))
    return [dict(r) for r in rows]


async def award_badge(pool, *, guild_id, user_discord_id, badge_name,
                      staff_discord_id):
    async with pool.acquire() as connection:
        async with connection.transaction():
            badge = await connection.fetchrow(
                """
                INSERT INTO badges (guild_id, name) VALUES ($1,$2)
                ON CONFLICT (guild_id, name) DO UPDATE
                    SET name=EXCLUDED.name
                RETURNING *
                """, str(guild_id), badge_name)
            await connection.execute(
                """
                INSERT INTO user_badges (
                    guild_id, discord_user_id, badge_id,
                    awarded_by_discord_id
                ) VALUES ($1,$2,$3,$4) ON CONFLICT DO NOTHING
                """, str(guild_id), str(user_discord_id),
                badge["id"], str(staff_discord_id))
    return dict(badge)


async def add_xp_reputation(pool, *, guild_id, user_discord_id,
                            xp=0, reputation=0):
    async with pool.acquire() as connection:
        await _ensure_wallet(connection, guild_id, user_discord_id)
        row = await connection.fetchrow(
            "UPDATE coin_wallets SET xp=xp+$3, "
            "reputation=reputation+$4, updated_at=NOW() "
            "WHERE guild_id=$1 AND discord_user_id=$2 RETURNING *",
            str(guild_id), str(user_discord_id), xp, reputation)
    return dict(row)
