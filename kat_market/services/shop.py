"""KAT Coins shop (V17): global + guild products, atomic purchases."""

import secrets
from typing import Any, Dict, List, Optional

from kat_market.services.economy import _apply, get_wallet

CATEGORIES = ("COSMETICS", "TITLES", "MARKETPLACE", "COLLECTIBLES",
              "BADGES", "COMMUNITY", "BUNDLES")


async def list_products(pool, *, guild_id: int,
                        category: Optional[str] = None
                        ) -> List[Dict[str, Any]]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT * FROM shop_items
            WHERE status='ACTIVE'
              AND (guild_id IS NULL OR guild_id=$1)
              AND ($2::text IS NULL OR category=$2)
              AND (expires_at IS NULL OR expires_at > NOW())
            ORDER BY category, price_coins
            """, str(guild_id), category)
    return [dict(r) for r in rows]


async def get_product(pool, *, guild_id: int, identifier) -> Optional[Dict]:
    """Lookup by numeric ID or product_key, global or guild."""
    async with pool.acquire() as conn:
        if str(identifier).isdigit():
            row = await conn.fetchrow(
                "SELECT * FROM shop_items WHERE id=$1 AND "
                "(guild_id IS NULL OR guild_id=$2)",
                int(identifier), str(guild_id))
        else:
            row = await conn.fetchrow(
                "SELECT * FROM shop_items WHERE product_key=$1 AND "
                "(guild_id IS NULL OR guild_id=$2)",
                str(identifier), str(guild_id))
    return dict(row) if row else None


async def buy(pool, *, guild_id: int, user_discord_id: int,
              identifier, idempotency_key: Optional[str] = None
              ) -> Dict[str, Any]:
    """Atomic: lock item, revalidate stock/limit/balance, deduct,
    deliver, record purchase. Idempotent per key."""
    key = idempotency_key or f"shop:{secrets.token_hex(12)}"
    async with pool.acquire() as conn:
        async with conn.transaction():
            existing = await conn.fetchrow(
                "SELECT * FROM shop_purchases WHERE guild_id=$1 "
                "AND idempotency_key=$2", str(guild_id), key)
            if existing:
                return {"purchase": dict(existing),
                        "already_processed": True}
            if str(identifier).isdigit():
                item = await conn.fetchrow(
                    "SELECT * FROM shop_items WHERE id=$1 AND "
                    "(guild_id IS NULL OR guild_id=$2) FOR UPDATE",
                    int(identifier), str(guild_id))
            else:
                item = await conn.fetchrow(
                    "SELECT * FROM shop_items WHERE product_key=$1 "
                    "AND (guild_id IS NULL OR guild_id=$2) "
                    "FOR UPDATE", str(identifier), str(guild_id))
            if item is None:
                available = await conn.fetch(
                    "SELECT product_key, name FROM shop_items "
                    "WHERE status='ACTIVE' AND (guild_id IS NULL "
                    "OR guild_id=$1) ORDER BY price_coins LIMIT 5",
                    str(guild_id))
                names = ", ".join(
                    f"{r['name']} ({r['product_key']})"
                    for r in available)
                raise ValueError(
                    "That product doesn't exist. Available: "
                    + (names or "none yet — ask staff."))
            item = dict(item)
            if item.get("status") != "ACTIVE":
                raise ValueError(
                    f"{item['name']} is currently unavailable "
                    f"({item.get('status')}).")
            if item.get("stock") is not None and item["stock"] <= 0:
                raise ValueError(f"{item['name']} is out of stock.")
            owned = await conn.fetchval(
                "SELECT COALESCE(SUM(quantity),0) FROM "
                "user_inventory WHERE guild_id=$1 AND "
                "discord_user_id=$2 AND shop_item_id=$3",
                str(guild_id), str(user_discord_id), item["id"])
            if item.get("is_permanent") and owned >= 1:
                raise ValueError(
                    f"You already own {item['name']} permanently.")
            if item.get("purchase_limit") and \
                    owned >= item["purchase_limit"]:
                raise ValueError(
                    f"Purchase limit reached for {item['name']}.")
            ledger, applied = await _apply(
                conn, guild_id=guild_id, user_id=user_discord_id,
                amount=-int(item["price_coins"]),
                entry_type="SHOP_PURCHASE",
                idempotency_key=key,
                note=f"Bought {item['name']}")
            if not applied:
                raise ValueError("Purchase already processed.")
            if item.get("stock") is not None:
                await conn.execute(
                    "UPDATE shop_items SET stock=stock-1, "
                    "status=CASE WHEN stock-1<=0 THEN "
                    "'OUT_OF_STOCK' ELSE status END WHERE id=$1",
                    item["id"])
            await conn.execute(
                """
                INSERT INTO user_inventory (guild_id,
                    discord_user_id, shop_item_id, item_name,
                    product_key, category)
                VALUES ($1,$2,$3,$4,$5,$6)
                """,
                str(guild_id), str(user_discord_id), item["id"],
                item["name"], item.get("product_key"),
                item.get("category"))
            purchase = await conn.fetchrow(
                """
                INSERT INTO shop_purchases (guild_id,
                    discord_user_id, shop_item_id, product_key,
                    item_name, price_coins, ledger_id,
                    idempotency_key)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *
                """,
                str(guild_id), str(user_discord_id), item["id"],
                item.get("product_key"), item["name"],
                item["price_coins"], ledger["id"], key)
    return {"purchase": dict(purchase), "item": item,
            "balance_after": ledger["balance_after"],
            "transaction_id": f"KAT-COIN-{purchase['id']:06d}"}


async def inventory(pool, *, guild_id: int, user_discord_id: int):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM user_inventory WHERE guild_id=$1 AND "
            "discord_user_id=$2 ORDER BY equipped DESC, "
            "acquired_at DESC",
            str(guild_id), str(user_discord_id))
    return [dict(r) for r in rows]


async def equip(pool, *, guild_id: int, user_discord_id: int,
                inventory_id: int, equip: bool = True):
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT * FROM user_inventory WHERE id=$1 AND "
                "guild_id=$2 AND discord_user_id=$3",
                inventory_id, str(guild_id), str(user_discord_id))
            if not row:
                raise ValueError("Inventory item not found.")
            if equip and row.get("category"):
                await conn.execute(
                    "UPDATE user_inventory SET equipped=FALSE "
                    "WHERE guild_id=$1 AND discord_user_id=$2 "
                    "AND category=$3",
                    str(guild_id), str(user_discord_id),
                    row["category"])
            await conn.execute(
                "UPDATE user_inventory SET equipped=$2 WHERE id=$1",
                inventory_id, equip)
            # Apply cosmetic to profile where applicable.
            key = row.get("product_key") or ""
            if equip and key.endswith("_theme"):
                await _set_profile_field(
                    conn, guild_id, user_discord_id, "theme",
                    key.replace("_theme", ""))
            elif equip and key.endswith("_banner"):
                await _set_profile_field(
                    conn, guild_id, user_discord_id, "banner_key",
                    key)
            elif equip and key.endswith("_frame"):
                await _set_profile_field(
                    conn, guild_id, user_discord_id, "frame_key",
                    key)
            elif equip and key.endswith("_title"):
                await _set_profile_field(
                    conn, guild_id, user_discord_id, "title",
                    row["item_name"].replace(" Title", ""))
    return dict(row)


async def _set_profile_field(conn, guild_id, user_id, field, value):
    await conn.execute(
        f"INSERT INTO profile_customisation (guild_id, "
        f"discord_user_id, {field}) VALUES ($1,$2,$3) "
        f"ON CONFLICT (guild_id, discord_user_id) DO UPDATE SET "
        f"{field}=EXCLUDED.{field}, updated_at=NOW()",
        str(guild_id), str(user_id), value)


async def use_item(pool, *, guild_id: int, user_discord_id: int,
                   inventory_id: int):
    """Consume a consumable only after its action succeeds.
    Highlight/refresh tokens are recorded as used (presentation
    only; never bypass review/cooldowns)."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT * FROM user_inventory WHERE id=$1 AND "
                "guild_id=$2 AND discord_user_id=$3 FOR UPDATE",
                inventory_id, str(guild_id), str(user_discord_id))
            if not row:
                raise ValueError("Inventory item not found.")
            if row.get("category") != "MARKETPLACE" or \
                    "token" not in (row.get("product_key") or ""):
                raise ValueError(
                    "This item is equipped, not consumed. "
                    "Use equip instead.")
            if row["quantity"] > 1:
                await conn.execute(
                    "UPDATE user_inventory SET quantity=quantity-1 "
                    "WHERE id=$1", inventory_id)
            else:
                await conn.execute(
                    "DELETE FROM user_inventory WHERE id=$1",
                    inventory_id)
    return dict(row)


async def refund(pool, *, guild_id: int, purchase_id: int,
                 actor_discord_id: int):
    """Compensating ledger entry; history never edited."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            purchase = await conn.fetchrow(
                "SELECT * FROM shop_purchases WHERE id=$1 AND "
                "guild_id=$2 FOR UPDATE",
                purchase_id, str(guild_id))
            if not purchase:
                raise ValueError("Purchase not found.")
            if purchase["refunded_at"]:
                raise ValueError("Already refunded.")
            ledger, _ = await _apply(
                conn, guild_id=guild_id,
                user_id=int(purchase["discord_user_id"]),
                amount=int(purchase["price_coins"]),
                entry_type="REFUND",
                idempotency_key=f"refund:{purchase_id}",
                note=f"Refund {purchase['item_name']}",
                actor=actor_discord_id)
            await conn.execute(
                "UPDATE shop_purchases SET refunded_at=NOW() "
                "WHERE id=$1", purchase_id)
            await conn.execute(
                "DELETE FROM user_inventory WHERE id IN ("
                "SELECT id FROM user_inventory WHERE guild_id=$1 "
                "AND discord_user_id=$2 AND shop_item_id=$3 "
                "ORDER BY acquired_at DESC LIMIT 1)",
                str(guild_id), purchase["discord_user_id"],
                purchase["shop_item_id"])
    return dict(ledger)


async def admin_upsert_product(pool, *, guild_id: Optional[int],
                               product_key: str, name: str,
                               price_coins: int, category: str,
                               status: str = "ACTIVE",
                               stock: Optional[int] = None,
                               is_permanent: bool = False,
                               description: Optional[str] = None):
    if price_coins <= 0:
        raise ValueError("Price must be positive.")
    if category not in CATEGORIES:
        raise ValueError("Invalid category.")
    if status not in ("DRAFT", "ACTIVE", "OUT_OF_STOCK",
                      "DISABLED", "EXPIRED"):
        raise ValueError("Invalid status.")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO shop_items (guild_id, product_key, name,
                description, price_coins, category, status, stock,
                is_permanent, is_active)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
            ON CONFLICT (product_key) WHERE product_key IS NOT NULL
            DO UPDATE SET name=EXCLUDED.name,
                description=EXCLUDED.description,
                price_coins=EXCLUDED.price_coins,
                category=EXCLUDED.category,
                status=EXCLUDED.status, stock=EXCLUDED.stock,
                is_permanent=EXCLUDED.is_permanent,
                is_active=EXCLUDED.is_active
            RETURNING *
            """,
            str(guild_id) if guild_id else None, product_key, name,
            description, price_coins, category, status, stock,
            is_permanent, status == "ACTIVE")
    return dict(row)


async def analytics(pool, *, guild_id: int):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT COUNT(*) AS purchases,
                   COALESCE(SUM(price_coins),0) AS coins_spent,
                   COUNT(*) FILTER (WHERE refunded_at IS NOT NULL)
                       AS refunds,
                   COUNT(*) FILTER (
                       WHERE delivery_status <> 'DELIVERED')
                       AS failed_deliveries
            FROM shop_purchases WHERE guild_id=$1
            """, str(guild_id))
    return dict(row)


async def purchase_history(pool, *, guild_id: int,
                           user_discord_id: int, limit: int = 15):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM shop_purchases WHERE guild_id=$1 AND "
            "discord_user_id=$2 ORDER BY created_at DESC LIMIT $3",
            str(guild_id), str(user_discord_id), limit)
    return [dict(r) for r in rows]
