"""Shared multi-category marketplace service (Milestone B).

Skins, Houses/Apartments, Businesses and Other Items share
``marketplace_listings``; Cars keep ``vehicle_listings`` with the
same lifecycle operations exposed here. Asking price is always
separate from sold price, and Mark Sold creates an UNVERIFIED sale
record -- only a transaction-confirmation workflow (Milestone E)
may set ``verified``.
"""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.marketplace_listings")

CATEGORIES = {"SKIN", "PROPERTY", "BUSINESS", "OTHER"}
BUSINESS_TYPES = [
    "24/7 Store", "Clothing Store", "Restaurant", "Gun Store",
    "Gas Station", "Parking Lot", "Transport Company",
    "Parcel Locker / Postamat", "Pickaxe Store", "Notary Agency",
]
OTHER_TYPES = ["Balloon", "Tag", "Skateboard", "Jetpack", "Other"]
PROPERTY_TYPES = ["House", "Apartment"]
PAGE_SIZE = 5
MAX_PENDING_PER_SELLER = 3
COOLDOWN_SECONDS = 60
LISTING_TTL_DAYS = 14


def validate_listing(
    category: str, subcategory: Optional[str], title: str,
    asking_price: int, details: Dict[str, Any],
) -> Tuple[str, Optional[str], str]:
    if category not in CATEGORIES:
        raise ValueError("Unknown marketplace category.")
    title = (title or "").strip()
    if not title:
        raise ValueError("A listing title/name is required.")
    if asking_price <= 0:
        raise ValueError("Asking price must be a positive number.")
    if category == "BUSINESS":
        if subcategory not in BUSINESS_TYPES:
            raise ValueError("Choose a valid business type.")
        if not str(details.get("location") or "").strip():
            raise ValueError("Business location is required.")
        revenue = details.get("daily_revenue")
        if not isinstance(revenue, int) or revenue < 0:
            raise ValueError("Daily revenue must be 0 or more.")
    if category == "PROPERTY" and subcategory not in PROPERTY_TYPES:
        raise ValueError("Choose House or Apartment.")
    if category == "OTHER" and subcategory not in OTHER_TYPES:
        raise ValueError("Choose a valid item type.")
    return category, subcategory, title[:160]


async def create_listing_atomic(
    pool, *, guild_id: int, seller_discord_id: int, category: str,
    subcategory: Optional[str], title: str, asking_price: int,
    details: Dict[str, Any], images: List[Dict[str, Any]],
    review_channel_id: int, public_channel_id: int,
) -> int:
    """Create listing+images with limits under an advisory lock."""
    category, subcategory, title = validate_listing(
        category, subcategory, title, asking_price, details
    )
    if not images:
        raise ValueError("At least one screenshot is required.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.fetchval(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                f"kat:market-submit:{guild_id}:{seller_discord_id}",
            )
            pending = await connection.fetchval(
                """
                SELECT COUNT(*) FROM marketplace_listings
                WHERE guild_id=$1 AND seller_discord_id=$2
                  AND status='PENDING'
                """,
                str(guild_id), str(seller_discord_id),
            )
            if pending is not None and int(pending) >= MAX_PENDING_PER_SELLER:
                raise ValueError(
                    "You already have 3 listings waiting for review."
                )
            recent = await connection.fetchval(
                """
                SELECT COUNT(*) FROM marketplace_listings
                WHERE guild_id=$1 AND seller_discord_id=$2
                  AND created_at > NOW() - ($3 || ' seconds')::interval
                """,
                str(guild_id), str(seller_discord_id),
                str(COOLDOWN_SECONDS),
            )
            if recent:
                raise ValueError(
                    "Please wait a minute between submissions."
                )
            duplicate = await connection.fetchval(
                """
                SELECT id FROM marketplace_listings
                WHERE guild_id=$1 AND seller_discord_id=$2
                  AND category=$3 AND LOWER(title)=LOWER($4)
                  AND asking_price=$5
                  AND COALESCE(details->>'location','')
                      = COALESCE($6,'')
                  AND status IN ('PENDING','APPROVED')
                ORDER BY id LIMIT 1
                """,
                str(guild_id), str(seller_discord_id), category,
                title, asking_price,
                str(details.get("location") or ""),
            )
            if duplicate is not None:
                raise ValueError(
                    f"You already have an active listing #{duplicate} "
                    "for this item at the same price."
                )
            listing_id = await connection.fetchval(
                """
                INSERT INTO marketplace_listings (
                    guild_id, seller_discord_id, category, subcategory,
                    title, asking_price, details, status, expires_at,
                    review_channel_id, public_channel_id
                ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,'APPROVED',
                    NOW() + ($8 || ' days')::interval, $9, $10)
                RETURNING id
                """,
                str(guild_id), str(seller_discord_id), category,
                subcategory, title, asking_price,
                json.dumps(details), str(LISTING_TTL_DAYS),
                str(review_channel_id), str(public_channel_id),
            )
            await connection.executemany(
                """
                INSERT INTO marketplace_images (
                    listing_id, image_type, bucket_name, object_key,
                    original_filename, content_type, file_size_bytes,
                    uploaded_by_discord_id, is_public
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                """,
                [
                    (
                        listing_id, image["image_type"],
                        image["bucket_name"], image["object_key"],
                        image.get("original_filename"),
                        image.get("content_type"),
                        image.get("file_size_bytes"),
                        str(seller_discord_id),
                        bool(image.get("is_public")),
                    )
                    for image in images
                ],
            )
            await connection.execute(
                """
                INSERT INTO listing_price_history (
                    guild_id, category, listing_id, old_price,
                    new_price, changed_by_discord_id
                ) VALUES ($1,$2,$3,NULL,$4,$5)
                """,
                str(guild_id), category, listing_id, asking_price,
                str(seller_discord_id),
            )
    return int(listing_id)


async def get_listing(pool, *, listing_id: int, guild_id: int):
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT * FROM marketplace_listings "
            "WHERE id=$1 AND guild_id=$2",
            listing_id, str(guild_id),
        )
    return dict(row) if row else None


async def get_images(pool, *, listing_id: int, guild_id: int):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT image.* FROM marketplace_images AS image
            JOIN marketplace_listings AS listing
              ON listing.id = image.listing_id
            WHERE image.listing_id=$1 AND listing.guild_id=$2
            ORDER BY image.id
            """,
            listing_id, str(guild_id),
        )
    return [dict(r) for r in rows]


async def search_listings(
    pool, *, guild_id: int, category: Optional[str] = None,
    query: str = "", max_price: Optional[int] = None,
    page: int = 0, page_size: int = PAGE_SIZE,
    seller_discord_id: Optional[int] = None,
    statuses: Tuple[str, ...] = ("APPROVED",),
) -> Tuple[List[Dict[str, Any]], int]:
    page = max(page, 0)
    async with pool.acquire() as connection:
        total = await connection.fetchval(
            """
            SELECT COUNT(*) FROM marketplace_listings
            WHERE guild_id=$1 AND status = ANY($2::varchar[])
              AND ($3::varchar IS NULL OR category=$3)
              AND ($4='' OR LOWER(title) LIKE '%' || LOWER($4) || '%')
              AND ($5::bigint IS NULL OR asking_price <= $5)
              AND ($6::varchar IS NULL OR seller_discord_id=$6)
            """,
            str(guild_id), list(statuses), category, query.strip(),
            max_price,
            str(seller_discord_id) if seller_discord_id else None,
        )
        rows = await connection.fetch(
            """
            SELECT * FROM marketplace_listings
            WHERE guild_id=$1 AND status = ANY($2::varchar[])
              AND ($3::varchar IS NULL OR category=$3)
              AND ($4='' OR LOWER(title) LIKE '%' || LOWER($4) || '%')
              AND ($5::bigint IS NULL OR asking_price <= $5)
              AND ($6::varchar IS NULL OR seller_discord_id=$6)
            ORDER BY created_at DESC, id DESC
            LIMIT $7 OFFSET $8
            """,
            str(guild_id), list(statuses), category, query.strip(),
            max_price,
            str(seller_discord_id) if seller_discord_id else None,
            page_size, page * page_size,
        )
    return [dict(r) for r in rows], int(total or 0)


async def decide_listing(
    pool, *, listing_id: int, guild_id: int,
    reviewer_discord_id: int, decision: str,
    reason: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if decision not in {"APPROVED", "REJECTED"}:
        raise ValueError("Decision must be APPROVED or REJECTED.")
    if decision == "REJECTED" and len((reason or "").strip()) < 3:
        raise ValueError("A rejection reason is required.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE marketplace_listings
                SET status=$3, reviewed_by_discord_id=$4,
                    reviewed_at=NOW(), rejection_reason=$5,
                    updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 AND status='PENDING'
                RETURNING *
                """,
                listing_id, str(guild_id), decision,
                str(reviewer_discord_id),
                (reason or "").strip() or None,
            )
            if row is None:
                return None
            listing = dict(row)
            await connection.execute(
                """
                INSERT INTO marketplace_reviews (
                    listing_id, guild_id, staff_discord_id,
                    reviewer_discord_id, decision, reason
                ) VALUES ($1,$2,$3,$3,$4,$5)
                """,
                listing_id, str(guild_id), str(reviewer_discord_id),
                decision, (reason or "").strip() or None,
            )
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=reviewer_discord_id,
                action_key=f"MARKET_{decision}",
                target_type="MARKETPLACE_LISTING",
                target_id=listing_id, reason=reason,
                details={"category": listing["category"]},
            )
    return listing


async def record_message_ids(
    pool, *, listing_id: int, guild_id: int,
    review_channel_id=None, review_message_id=None,
    public_channel_id=None, public_message_id=None,
) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE marketplace_listings SET
                review_channel_id=COALESCE($3, review_channel_id),
                review_message_id=COALESCE($4, review_message_id),
                public_channel_id=COALESCE($5, public_channel_id),
                public_message_id=COALESCE($6, public_message_id),
                updated_at=NOW()
            WHERE id=$1 AND guild_id=$2
            """,
            listing_id, str(guild_id),
            str(review_channel_id) if review_channel_id else None,
            str(review_message_id) if review_message_id else None,
            str(public_channel_id) if public_channel_id else None,
            str(public_message_id) if public_message_id else None,
        )


async def edit_listing(
    pool, *, listing_id: int, guild_id: int, seller_discord_id: int,
    new_title: Optional[str] = None,
    new_price: Optional[int] = None,
) -> Dict[str, Any]:
    """Seller edit; material changes to APPROVED listings re-review."""
    if new_price is not None and new_price <= 0:
        raise ValueError("Asking price must be positive.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                SELECT * FROM marketplace_listings
                WHERE id=$1 AND guild_id=$2 AND seller_discord_id=$3
                FOR UPDATE
                """,
                listing_id, str(guild_id), str(seller_discord_id),
            )
            if row is None:
                raise ValueError("Listing not found or not yours.")
            listing = dict(row)
            if listing["status"] in {"SOLD", "REMOVED", "REJECTED"}:
                raise ValueError("This listing can no longer be edited.")
            title = (new_title or listing["title"]).strip()[:160]
            price = new_price or listing["asking_price"]
            material = (
                title != listing["title"]
                or price != listing["asking_price"]
            )
            status = listing["status"]
            if material and status == "APPROVED":
                status = "PENDING"
            updated = await connection.fetchrow(
                """
                UPDATE marketplace_listings
                SET title=$4, asking_price=$5, status=$6,
                    updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 AND seller_discord_id=$3
                RETURNING *
                """,
                listing_id, str(guild_id), str(seller_discord_id),
                title, price, status,
            )
            if price != listing["asking_price"]:
                await connection.execute(
                    """
                    INSERT INTO listing_price_history (
                        guild_id, category, listing_id, old_price,
                        new_price, changed_by_discord_id
                    ) VALUES ($1,$2,$3,$4,$5,$6)
                    """,
                    str(guild_id), listing["category"], listing_id,
                    listing["asking_price"], price,
                    str(seller_discord_id),
                )
    return dict(updated)


async def mark_sold(
    pool, *, listing_id: int, guild_id: int, seller_discord_id: int,
    sold_price: Optional[int] = None,
    buyer_discord_id: Optional[int] = None,
    table: str = "marketplace_listings", category: str = "OTHER",
) -> Dict[str, Any]:
    """Seller marks sold: sale record stays UNVERIFIED."""
    if sold_price is not None and sold_price <= 0:
        raise ValueError("Sold price must be positive.")
    if table not in {"marketplace_listings", "vehicle_listings"}:
        raise ValueError("Unknown listing table.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                f"""
                UPDATE {table}
                SET status='SOLD', sold_price=$4,
                    sale_verified=FALSE, updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 AND seller_discord_id=$3
                  AND status IN ('APPROVED','PENDING')
                RETURNING *
                """,
                listing_id, str(guild_id), str(seller_discord_id),
                sold_price,
            )
            if row is None:
                raise ValueError(
                    "Listing not found, not yours, or already closed."
                )
            listing = dict(row)
            cat = listing.get("category") or category
            await connection.execute(
                """
                INSERT INTO listing_sale_records (
                    guild_id, category, listing_id, seller_discord_id,
                    buyer_discord_id, sold_price, verified, status,
                    marked_by_discord_id
                ) VALUES ($1,$2,$3,$4,$5,$6,FALSE,'SELLER_MARKED',$4)
                """,
                str(guild_id), cat, listing_id,
                str(seller_discord_id),
                str(buyer_discord_id) if buyer_discord_id else None,
                sold_price,
            )
    return listing


async def renew_listing(
    pool, *, listing_id: int, guild_id: int, seller_discord_id: int,
    table: str = "marketplace_listings",
) -> Dict[str, Any]:
    if table not in {"marketplace_listings", "vehicle_listings"}:
        raise ValueError("Unknown listing table.")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            f"""
            UPDATE {table}
            SET status='APPROVED',
                expires_at=NOW() + ($4 || ' days')::interval,
                updated_at=NOW()
            WHERE id=$1 AND guild_id=$2 AND seller_discord_id=$3
              AND status='EXPIRED'
            RETURNING *
            """,
            listing_id, str(guild_id), str(seller_discord_id),
            str(LISTING_TTL_DAYS),
        )
    if row is None:
        raise ValueError("Only your expired listings can be renewed.")
    return dict(row)


async def expire_due_listings(pool) -> int:
    async with pool.acquire() as connection:
        result = await connection.execute(
            """
            UPDATE marketplace_listings SET status='EXPIRED',
                updated_at=NOW()
            WHERE status='APPROVED' AND expires_at IS NOT NULL
              AND expires_at <= NOW()
            """
        )
        result2 = await connection.execute(
            """
            UPDATE vehicle_listings SET status='EXPIRED',
                updated_at=NOW()
            WHERE status='APPROVED' AND expires_at IS NOT NULL
              AND expires_at <= NOW()
            """
        )
    def _count(tag):
        try:
            return int(str(tag).split()[-1])
        except Exception:
            return 0
    return _count(result) + _count(result2)


async def price_history(
    pool, *, category: str, listing_id: int
) -> List[Dict[str, Any]]:
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT * FROM listing_price_history
            WHERE category=$1 AND listing_id=$2 ORDER BY id
            """,
            category, listing_id,
        )
    return [dict(r) for r in rows]


# ---- Cars (vehicle_listings) search/manage -------------------------

async def search_cars(
    pool, *, guild_id: int, query: str = "",
    max_price: Optional[int] = None, page: int = 0,
    seller_discord_id: Optional[int] = None,
    statuses: Tuple[str, ...] = ("APPROVED",),
) -> Tuple[List[Dict[str, Any]], int]:
    page = max(page, 0)
    async with pool.acquire() as connection:
        total = await connection.fetchval(
            """
            SELECT COUNT(*) FROM vehicle_listings
            WHERE guild_id=$1 AND status = ANY($2::varchar[])
              AND ($3='' OR LOWER(car_name) LIKE '%' || LOWER($3) || '%')
              AND ($4::bigint IS NULL OR asking_price <= $4)
              AND ($5::varchar IS NULL OR seller_discord_id=$5)
            """,
            str(guild_id), list(statuses), query.strip(), max_price,
            str(seller_discord_id) if seller_discord_id else None,
        )
        rows = await connection.fetch(
            """
            SELECT * FROM vehicle_listings
            WHERE guild_id=$1 AND status = ANY($2::varchar[])
              AND ($3='' OR LOWER(car_name) LIKE '%' || LOWER($3) || '%')
              AND ($4::bigint IS NULL OR asking_price <= $4)
              AND ($5::varchar IS NULL OR seller_discord_id=$5)
            ORDER BY created_at DESC, id DESC LIMIT $6 OFFSET $7
            """,
            str(guild_id), list(statuses), query.strip(), max_price,
            str(seller_discord_id) if seller_discord_id else None,
            PAGE_SIZE, page * PAGE_SIZE,
        )
    return [dict(r) for r in rows], int(total or 0)


async def edit_car_price(
    pool, *, listing_id: int, guild_id: int, seller_discord_id: int,
    new_price: int,
) -> Dict[str, Any]:
    if new_price <= 0:
        raise ValueError("Asking price must be positive.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                SELECT * FROM vehicle_listings
                WHERE id=$1 AND guild_id=$2 AND seller_discord_id=$3
                FOR UPDATE
                """,
                listing_id, str(guild_id), str(seller_discord_id),
            )
            if row is None:
                raise ValueError("Listing not found or not yours.")
            listing = dict(row)
            if listing["status"] in {"SOLD", "REJECTED"}:
                raise ValueError("This listing can no longer be edited.")
            status = (
                "PENDING" if listing["status"] == "APPROVED"
                and new_price != listing["asking_price"]
                else listing["status"]
            )
            updated = await connection.fetchrow(
                """
                UPDATE vehicle_listings
                SET asking_price=$4, status=$5, updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 AND seller_discord_id=$3
                RETURNING *
                """,
                listing_id, str(guild_id), str(seller_discord_id),
                new_price, status,
            )
            if new_price != listing["asking_price"]:
                await connection.execute(
                    """
                    INSERT INTO listing_price_history (
                        guild_id, category, listing_id, old_price,
                        new_price, changed_by_discord_id
                    ) VALUES ($1,'CAR',$2,$3,$4,$5)
                    """,
                    str(guild_id), listing_id,
                    listing["asking_price"], new_price,
                    str(seller_discord_id),
                )
    return dict(updated)
