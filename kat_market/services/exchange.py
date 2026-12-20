"""KAT Coins -> Grand Mobile GC exchange (V39, gated OFF).

1 KAT Coin = 100 GC default. Staff complete in-game transfer
manually and confirm; bot never claims auto-transfer.
"""

RATE_GC_PER_COIN = 100
MIN_COINS = 100


def calculate(kat_coins: int, rate: int = RATE_GC_PER_COIN) -> int:
    if int(kat_coins) < MIN_COINS:
        raise ValueError(f"Minimum exchange is {MIN_COINS} KAT Coins.")
    return int(kat_coins) * int(rate)


async def request_exchange(pool, *, guild_id, user_discord_id,
                           player_name, ingame_id, game_server,
                           kat_coins):
    from kat_market.services import quality
    if await quality.is_paused(pool, control_key="GAME_EXCHANGE"):
        raise ValueError(
            "Game cash exchange is not enabled yet. The Global "
            "Creator must enable it after confirming game rules.")
    gc_amount = calculate(kat_coins)
    from kat_market.services.economy import _apply, _ensure_wallet
    async with pool.acquire() as conn:
        async with conn.transaction():
            await _ensure_wallet(conn, guild_id, user_discord_id)
            wallet = await conn.fetchrow(
                "SELECT balance FROM coin_wallets WHERE "
                "guild_id=$1 AND discord_user_id=$2 FOR UPDATE",
                str(guild_id), str(user_discord_id))
            if not wallet or int(wallet["balance"]) < int(kat_coins):
                raise ValueError("Insufficient KAT Coins.")
            await _apply(
                conn, guild_id=guild_id, user_id=user_discord_id,
                amount=-int(kat_coins),
                entry_type="GAME_EXCHANGE",
                idempotency_key=(
                    f"exchange:{guild_id}:{user_discord_id}:"
                    f"{kat_coins}:{ingame_id}"))
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO game_exchanges (guild_id, "
            "user_discord_id, player_name, ingame_id, "
            "game_server, kat_coins, gc_amount) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING *",
            str(guild_id), str(user_discord_id), player_name,
            ingame_id, game_server, int(kat_coins), gc_amount)
    result = dict(row)
    result["public_id"] = f"KAT-EXCHANGE-{result['id']:06d}"
    return result


async def decide_exchange(pool, *, exchange_id, staff_id,
                          approve: bool):
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT * FROM game_exchanges WHERE id=$1 "
                "FOR UPDATE", int(exchange_id))
            if not row or row["status"] != "PENDING":
                raise ValueError("Exchange not pending.")
            status = "COMPLETED" if approve else "REJECTED"
            await conn.execute(
                "UPDATE game_exchanges SET status=$2, "
                "staff_discord_id=$3, completed_at=NOW() "
                "WHERE id=$1", int(exchange_id), status,
                str(staff_id))
    if not approve:
        from kat_market.services.economy import credit
        await credit(
            pool, guild_id=row["guild_id"],
            user_discord_id=row["user_discord_id"],
            amount=int(row["kat_coins"]),
            entry_type="GAME_EXCHANGE_REFUND",
            idempotency_key=f"exchange-refund:{exchange_id}")
    return status
