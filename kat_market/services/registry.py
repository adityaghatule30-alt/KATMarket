"""Central permanent record registry (V26).

Public IDs derive from database primary keys (never reused):
KAT-VEH-000145, KAT-DEAL-000184, KAT-TICKET-000071...
Neon is authoritative; Discord announcements are outbox-driven.
"""

import json
import re
from typing import Any, Dict, Optional

PREFIXES = {
    "VEHICLE": "KAT-VEH", "SKIN": "KAT-SKIN",
    "PROPERTY": "KAT-PROP", "BUSINESS": "KAT-BIZ",
    "OTHER": "KAT-ITEM", "DEAL": "KAT-DEAL",
    "TRANSACTION": "KAT-TXN", "TICKET": "KAT-TICKET",
    "SECURITY": "KAT-CASE", "EVENT": "KAT-EVENT",
    "ADVERTISEMENT": "KAT-AD", "DONATION": "KAT-DON",
}
_ID_RE = re.compile(
    r"^KAT-(VEH|SKIN|PROP|BIZ|ITEM|DEAL|TXN|TICKET|CASE|EVENT|"
    r"AD|DON)-(\d{6,})$")


def public_id(record_type: str, primary_key: int) -> str:
    prefix = PREFIXES.get(record_type.upper())
    if not prefix:
        raise ValueError(f"Unknown record type {record_type}")
    return f"{prefix}-{int(primary_key):06d}"


def parse_public_id(value: str):
    match = _ID_RE.match((value or "").strip().upper())
    if not match:
        return None
    return match.group(1), int(match.group(2))


async def register_record(pool, *, record_type, related_table,
                          related_id, origin_guild_id=None,
                          owner_discord_id=None, title=None,
                          status="ACTIVE", visibility="PUBLIC",
                          payload=None):
    pid = public_id(record_type, related_id)
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO central_records (public_id, record_type,
                    origin_guild_id, owner_discord_id, related_table,
                    related_id, title, status, visibility, payload)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb)
                ON CONFLICT (related_table, related_id) DO UPDATE
                    SET status=EXCLUDED.status,
                        title=COALESCE(EXCLUDED.title,
                                       central_records.title),
                        updated_at=NOW()
                RETURNING *
                """, pid, record_type.upper(),
                str(origin_guild_id) if origin_guild_id else None,
                str(owner_discord_id) if owner_discord_id else None,
                related_table, int(related_id), title, status,
                visibility, json.dumps(payload or {}))
            await conn.execute(
                "INSERT INTO central_outbox (event_type, "
                "origin_guild_id, public_id, payload, "
                "idempotency_key) VALUES ($1,$2,$3,$4::jsonb,$5) "
                "ON CONFLICT (idempotency_key) DO NOTHING",
                f"{record_type.upper()}_{status}",
                str(origin_guild_id) if origin_guild_id else None,
                pid, json.dumps(payload or {}),
                f"record:{pid}:{status}")
    return dict(row)


async def register_verified_deal(pool, *, sale_record_id,
                                 listing_public_id=None,
                                 category=None, item_name=None,
                                 seller_discord_id=None,
                                 buyer_discord_id=None,
                                 origin_guild_id=None,
                                 middleman_discord_id=None,
                                 final_price, currency="GC"):
    """One permanent deal per verified sale record. Idempotent."""
    if not final_price or int(final_price) <= 0:
        raise ValueError("Final verified price must be positive.")
    deal_id = public_id("DEAL", sale_record_id)
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO deal_registry (deal_id,
                    listing_public_id, category, item_name,
                    seller_discord_id, buyer_discord_id,
                    origin_guild_id, middleman_discord_id,
                    final_price, currency, sale_record_id)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                ON CONFLICT (sale_record_id) DO UPDATE
                    SET deal_id=deal_registry.deal_id
                RETURNING *
                """, deal_id, listing_public_id, category, item_name,
                str(seller_discord_id) if seller_discord_id else None,
                str(buyer_discord_id) if buyer_discord_id else None,
                str(origin_guild_id) if origin_guild_id else None,
                str(middleman_discord_id)
                if middleman_discord_id else None,
                int(final_price), currency, int(sale_record_id))
            await conn.execute(
                "INSERT INTO central_outbox (event_type, "
                "origin_guild_id, public_id, payload, "
                "idempotency_key) VALUES "
                "('DEAL_VERIFIED',$1,$2,$3::jsonb,$4) "
                "ON CONFLICT (idempotency_key) DO NOTHING",
                str(origin_guild_id) if origin_guild_id else None,
                deal_id,
                json.dumps({"item": item_name,
                            "price": int(final_price)}),
                f"deal:{deal_id}:verified")
    return dict(row)


async def find(pool, *, public_id_value, requester_discord_id,
               is_staff=False) -> Optional[Dict[str, Any]]:
    parsed = parse_public_id(public_id_value)
    if not parsed:
        raise ValueError(
            "Invalid ID format. Example: KAT-DEAL-000184")
    prefix, pk = parsed
    pid = f"KAT-{prefix}-{pk:06d}"
    async with pool.acquire() as conn:
        if prefix == "DEAL":
            row = await conn.fetchrow(
                "SELECT * FROM deal_registry WHERE deal_id=$1", pid)
            if not row:
                return None
            record = dict(row)
            participant = str(requester_discord_id) in (
                record.get("seller_discord_id"),
                record.get("buyer_discord_id"))
            if not (participant or is_staff):
                # Public summary only: no identities.
                for field in ("seller_discord_id",
                              "buyer_discord_id",
                              "middleman_discord_id"):
                    record[field] = None
            record["public_id"] = pid
            record["record_type"] = "DEAL"
            return record
        row = await conn.fetchrow(
            "SELECT * FROM central_records WHERE public_id=$1", pid)
        if row:
            record = dict(row)
            if record["visibility"] in ("STAFF", "RESTRICTED") \
                    and not is_staff:
                return None
            if record["visibility"] == "PARTICIPANT" and not (
                    is_staff or str(requester_discord_id)
                    == record.get("owner_discord_id")):
                return None
            return record
        # Fall back to source tables by primary key.
        sources = {
            "VEH": ("vehicle_listings", "car_name"),
            "TICKET": ("support_reports", "title"),
            "CASE": ("scam_reports", None),
            "EVENT": ("events", "title"),
            "AD": ("advertisements", "title"),
            "DON": ("donations", None),
        }
        if prefix in sources:
            table, title_col = sources[prefix]
            try:
                row = await conn.fetchrow(
                    f"SELECT * FROM {table} WHERE id=$1", pk)
            except Exception:
                row = None
            if row:
                data = dict(row)
                return {
                    "public_id": pid, "record_type": prefix,
                    "title": data.get(title_col) if title_col
                    else pid,
                    "status": data.get("status", "ACTIVE"),
                    "origin_guild_id": data.get("guild_id"),
                    "created_at": data.get("created_at"),
                }
    return None


async def pending_announcements(pool, *, limit=20):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM central_outbox WHERE status='PENDING' "
            "ORDER BY created_at LIMIT $1", limit)
    return [dict(r) for r in rows]


async def mark_announced(pool, *, outbox_id, success=True):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE central_outbox SET attempts=attempts+1, "
            "status=$2, processed_at=NOW() WHERE id=$1",
            outbox_id, "DONE" if success else "PENDING")
