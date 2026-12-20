"""Vehicle catalogue + wishlist service (Milestone C).

Catalogue records are shared reference data (name, aliases, state
price); seller listings stay independent with their own asking
price, screenshots, owner count and history. Conflicting catalogue
information is never overwritten silently: staff correction is an
explicit, audited operation. Wishlist entries expire after 15 days
and match notifications are deduplicated per entry+listing.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.catalogue")
WISHLIST_TTL_DAYS = 15
MAX_WISHLIST_PER_USER = 10


def normalize_name(name: str) -> str:
    lowered = (name or "").strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


async def find_catalogue(pool, *, guild_id: int, query: str):
    """Find by exact normalized name or alias."""
    normalized = normalize_name(query)
    if not normalized:
        return None
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            SELECT catalogue.* FROM vehicle_catalogue AS catalogue
            LEFT JOIN vehicle_catalogue_aliases AS alias
              ON alias.catalogue_id = catalogue.id
             AND alias.guild_id = catalogue.guild_id
            WHERE catalogue.guild_id = $1
              AND catalogue.status = 'ACTIVE'
              AND (catalogue.normalized_name = $2
                   OR alias.normalized_alias = $2)
            ORDER BY catalogue.id LIMIT 1
            """,
            str(guild_id), normalized,
        )
    return dict(row) if row else None


async def search_catalogue(
    pool, *, guild_id: int, query: str = "", limit: int = 10
) -> List[Dict[str, Any]]:
    normalized = normalize_name(query)
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT catalogue.*,
                   COALESCE(
                       ARRAY_AGG(alias.alias)
                           FILTER (WHERE alias.alias IS NOT NULL),
                       ARRAY[]::varchar[]
                   ) AS aliases
            FROM vehicle_catalogue AS catalogue
            LEFT JOIN vehicle_catalogue_aliases AS alias
              ON alias.catalogue_id = catalogue.id
            WHERE catalogue.guild_id = $1
              AND catalogue.status = 'ACTIVE'
              AND ($2 = ''
                   OR catalogue.normalized_name LIKE '%' || $2 || '%'
                   OR alias.normalized_alias LIKE '%' || $2 || '%')
            GROUP BY catalogue.id
            ORDER BY catalogue.name
            LIMIT $3
            """,
            str(guild_id), normalized, limit,
        )
    return [dict(r) for r in rows]


async def get_or_create_catalogue(
    pool, *, guild_id: int, name: str,
    state_price: Optional[int], actor_discord_id: int,
) -> Tuple[Dict[str, Any], bool]:
    """Reuse existing record; report price conflict, never overwrite.

    Returns (catalogue, price_conflict).
    """
    existing = await find_catalogue(
        pool, guild_id=guild_id, query=name)
    if existing is not None:
        conflict = bool(
            state_price and existing.get("state_price")
            and int(existing["state_price"]) != int(state_price))
        return existing, conflict
    normalized = normalize_name(name)
    if not normalized:
        raise ValueError("Vehicle name is required.")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO vehicle_catalogue (
                guild_id, name, normalized_name, state_price,
                created_by_discord_id, updated_by_discord_id
            ) VALUES ($1,$2,$3,$4,$5,$5)
            ON CONFLICT (guild_id, normalized_name)
            DO UPDATE SET updated_at = NOW()
            RETURNING *
            """,
            str(guild_id), name.strip()[:160], normalized,
            state_price, str(actor_discord_id),
        )
    return dict(row), False


async def staff_correct_catalogue(
    pool, *, guild_id: int, catalogue_id: int,
    actor_discord_id: int, state_price: Optional[int] = None,
    name: Optional[str] = None,
) -> Dict[str, Any]:
    """Explicit audited staff correction of catalogue data."""
    if state_price is not None and state_price <= 0:
        raise ValueError("State price must be positive.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE vehicle_catalogue SET
                    state_price = COALESCE($3, state_price),
                    name = COALESCE($4, name),
                    normalized_name = COALESCE($5, normalized_name),
                    updated_by_discord_id = $6,
                    updated_at = NOW()
                WHERE id = $1 AND guild_id = $2
                RETURNING *
                """,
                catalogue_id, str(guild_id), state_price,
                name.strip()[:160] if name else None,
                normalize_name(name) if name else None,
                str(actor_discord_id),
            )
            if row is None:
                raise ValueError("Catalogue entry not found.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key="CATALOGUE_CORRECTED",
                target_type="VEHICLE_CATALOGUE",
                target_id=catalogue_id,
                reason="Staff catalogue correction",
                details={"state_price": state_price, "name": name},
            )
    return dict(row)


async def add_alias(
    pool, *, guild_id: int, catalogue_id: int, alias: str,
    actor_discord_id: int,
) -> Dict[str, Any]:
    normalized = normalize_name(alias)
    if not normalized:
        raise ValueError("Alias is required.")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO vehicle_catalogue_aliases (
                guild_id, catalogue_id, alias, normalized_alias,
                created_by_discord_id
            ) VALUES ($1,$2,$3,$4,$5)
            ON CONFLICT (guild_id, normalized_alias) DO NOTHING
            RETURNING *
            """,
            str(guild_id), catalogue_id, alias.strip()[:160],
            normalized, str(actor_discord_id),
        )
    if row is None:
        raise ValueError("That alias already exists in this server.")
    return dict(row)


async def add_wishlist(
    pool, *, guild_id: int, user_discord_id: int, query: str,
    max_price: Optional[int] = None,
) -> Dict[str, Any]:
    normalized = normalize_name(query)
    if not normalized:
        raise ValueError("Tell me which vehicle you want.")
    if max_price is not None and max_price <= 0:
        raise ValueError("Max price must be positive.")
    catalogue = await find_catalogue(
        pool, guild_id=guild_id, query=query)
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.fetchval(
                "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
                f"kat:wishlist:{guild_id}:{user_discord_id}",
            )
            count = await connection.fetchval(
                """
                SELECT COUNT(*) FROM wishlist_entries
                WHERE guild_id=$1 AND user_discord_id=$2
                  AND status='ACTIVE' AND expires_at > NOW()
                """,
                str(guild_id), str(user_discord_id),
            )
            if count is not None and int(count) >= MAX_WISHLIST_PER_USER:
                raise ValueError(
                    f"Wishlist is full ({MAX_WISHLIST_PER_USER} entries).")
            duplicate = await connection.fetchval(
                """
                SELECT id FROM wishlist_entries
                WHERE guild_id=$1 AND user_discord_id=$2
                  AND normalized_query=$3 AND status='ACTIVE'
                  AND expires_at > NOW()
                LIMIT 1
                """,
                str(guild_id), str(user_discord_id), normalized,
            )
            if duplicate is not None:
                raise ValueError(
                    f"Already on your wishlist (#{duplicate}).")
            row = await connection.fetchrow(
                """
                INSERT INTO wishlist_entries (
                    guild_id, user_discord_id, catalogue_id,
                    query_text, normalized_query, max_price,
                    expires_at
                ) VALUES ($1,$2,$3,$4,$5,$6,
                    NOW() + ($7 || ' days')::interval)
                RETURNING *
                """,
                str(guild_id), str(user_discord_id),
                catalogue["id"] if catalogue else None,
                query.strip()[:160], normalized, max_price,
                str(WISHLIST_TTL_DAYS),
            )
    return dict(row)


async def list_wishlist(pool, *, guild_id: int, user_discord_id: int):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT * FROM wishlist_entries
            WHERE guild_id=$1 AND user_discord_id=$2
              AND status='ACTIVE'
            ORDER BY expires_at
            """,
            str(guild_id), str(user_discord_id),
        )
    return [dict(r) for r in rows]


async def remove_wishlist(
    pool, *, guild_id: int, user_discord_id: int, entry_id: int
) -> bool:
    async with pool.acquire() as connection:
        result = await connection.execute(
            """
            UPDATE wishlist_entries SET status='REMOVED',
                updated_at=NOW()
            WHERE id=$1 AND guild_id=$2 AND user_discord_id=$3
              AND status='ACTIVE'
            """,
            entry_id, str(guild_id), str(user_discord_id),
        )
    return str(result).endswith(" 1")


async def renew_wishlist(
    pool, *, guild_id: int, user_discord_id: int, entry_id: int
) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            UPDATE wishlist_entries SET status='ACTIVE',
                expires_at = NOW() + ($4 || ' days')::interval,
                expiry_notified_at = NULL, updated_at=NOW()
            WHERE id=$1 AND guild_id=$2 AND user_discord_id=$3
              AND status IN ('ACTIVE','EXPIRED')
            RETURNING *
            """,
            entry_id, str(guild_id), str(user_discord_id),
            str(WISHLIST_TTL_DAYS),
        )
    if row is None:
        raise ValueError("Wishlist entry not found.")
    return dict(row)


async def expire_wishlist_entries(pool) -> List[Dict[str, Any]]:
    """Expire due entries; return those needing an expiry notice."""
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            UPDATE wishlist_entries SET status='EXPIRED',
                updated_at=NOW()
            WHERE status='ACTIVE' AND expires_at <= NOW()
            RETURNING *
            """
        )
    return [dict(r) for r in rows]


async def match_wishlist_for_listing(
    pool, *, guild_id: int, listing_id: int, car_name: str,
    asking_price: int, catalogue_id: Optional[int] = None,
    seller_discord_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Claim match notifications (deduped) for a new approved listing."""
    normalized = normalize_name(car_name)
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT entry.* FROM wishlist_entries AS entry
            WHERE entry.guild_id=$1 AND entry.status='ACTIVE'
              AND entry.expires_at > NOW()
              AND ($5::varchar IS NULL
                   OR entry.user_discord_id <> $5)
              AND (entry.max_price IS NULL
                   OR entry.max_price >= $4)
              AND (
                    ($3::bigint IS NOT NULL
                     AND entry.catalogue_id = $3)
                    OR entry.normalized_query = $2
                    OR $2 LIKE '%' || entry.normalized_query || '%'
                  )
            """,
            str(guild_id), normalized, catalogue_id, asking_price,
            str(seller_discord_id) if seller_discord_id else None,
        )
        matched = []
        for row in rows:
            inserted = await connection.fetchval(
                """
                INSERT INTO wishlist_notifications (
                    wishlist_entry_id, listing_id
                ) VALUES ($1,$2)
                ON CONFLICT (wishlist_entry_id, listing_id)
                DO NOTHING
                RETURNING id
                """,
                row["id"], listing_id,
            )
            if inserted is not None:
                matched.append(dict(row))
    return matched


# --- Reference image (V21) -------------------------------------------
# Shared catalogue reference image only. NOT ownership proof;
# seller car + licence screenshots stay on individual listings,
# licence always private.

MAX_IMAGE_BYTES = 8 * 1024 * 1024
_IMAGE_TYPES = {
    "image/png": (".png", lambda d: d.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/jpeg": (".jpg", lambda d: d.startswith(b"\xff\xd8\xff")),
    "image/webp": (".webp",
                   lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP"),
    "image/gif": (".gif", lambda d: d[:6] in (b"GIF87a", b"GIF89a")),
}


def validate_image(*, filename, content_type, data):
    """Return (mime, extension) or raise ValueError."""
    if not data:
        raise ValueError("Image attachment is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(
            f"Image too large (max {MAX_IMAGE_BYTES // 1024 // 1024} MB).")
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime not in _IMAGE_TYPES:
        raise ValueError(
            "Only PNG, JPEG, WEBP or GIF images are accepted.")
    extension, magic = _IMAGE_TYPES[mime]
    name = (filename or "").lower()
    allowed_exts = {extension, ".jpeg"} if mime == "image/jpeg" \
        else {extension}
    if not any(name.endswith(ext) for ext in allowed_exts):
        raise ValueError(
            f"File extension does not match {mime}.")
    if not magic(data):
        raise ValueError(
            "File content is not a genuine image of that type.")
    return mime, extension


async def set_reference_image(pool, *, catalogue_id, guild_id,
                              filename, content_type, data,
                              actor_discord_id, upload=None,
                              delete=None, bucket=None):
    """Validate, upload to Neon Object Storage, persist metadata.
    On DB failure the uploaded object is cleaned up."""
    mime, extension = validate_image(
        filename=filename, content_type=content_type, data=data)
    if upload is None:
        from kat_market.services.object_storage import (
            get_bucket_name, upload_object)
        upload = upload_object
        bucket = bucket or get_bucket_name()
    if delete is None:
        from kat_market.services.object_storage import delete_object
        delete = delete_object
    object_key = (f"catalogue/vehicles/{catalogue_id}/"
                  f"reference-image{extension}")
    await upload(object_key, data, mime)
    try:
        async with pool.acquire() as connection:
            async with connection.transaction():
                old = await connection.fetchrow(
                    "SELECT reference_image_key FROM "
                    "vehicle_catalogue WHERE id=$1 AND guild_id=$2 "
                    "FOR UPDATE", catalogue_id, str(guild_id))
                if old is None:
                    raise ValueError("Catalogue entry not found.")
                if old["reference_image_key"] and \
                        old["reference_image_key"] != object_key:
                    await connection.execute(
                        "INSERT INTO catalogue_image_history "
                        "(catalogue_id, object_key, "
                        "replaced_by_discord_id) VALUES ($1,$2,$3)",
                        catalogue_id, old["reference_image_key"],
                        str(actor_discord_id))
                row = await connection.fetchrow(
                    """
                    UPDATE vehicle_catalogue SET
                        reference_image_key=$3,
                        reference_image_bucket=$4,
                        reference_image_mime=$5,
                        reference_image_size=$6,
                        reference_image_updated_at=NOW(),
                        updated_by_discord_id=$7, updated_at=NOW()
                    WHERE id=$1 AND guild_id=$2 RETURNING *
                    """, catalogue_id, str(guild_id), object_key,
                    bucket, mime, len(data), str(actor_discord_id))
    except Exception:
        try:
            await delete(object_key)
        except Exception:
            pass
        raise
    return dict(row)
