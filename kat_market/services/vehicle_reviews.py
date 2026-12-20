"""Vehicle listing review decisions (database layer).

The decision itself is one atomic transaction:

* a conditional ``UPDATE ... WHERE status = 'PENDING'`` claims the
  listing, so duplicate clicks and simultaneous approve/reject attempts
  produce exactly one winner;
* the ``vehicle_listing_reviews`` record, the ``staff_audit_logs``
  record and the ``staff_members`` registry row commit together with
  the status change;
* Discord message edits and seller DMs happen afterwards, outside the
  transaction, so a Discord failure can never roll back a decision.

Original listing rows and evidence rows are never deleted here.
Asking price is never treated as a verified sold price.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.vehicle_reviews")

DECISION_APPROVED = "APPROVED"
DECISION_REJECTED = "REJECTED"
VALID_DECISIONS = {DECISION_APPROVED, DECISION_REJECTED}

MIN_REJECTION_REASON_LENGTH = 3
MAX_REJECTION_REASON_LENGTH = 500


@dataclass
class DecisionOutcome:
    """Result of one approve/reject attempt."""

    # "approved" | "rejected" | "already_decided" | "not_found"
    outcome: str
    listing: Optional[Dict[str, Any]] = None

    @property
    def decided_now(self) -> bool:
        return self.outcome in {"approved", "rejected"}


def validate_decision(decision: str, reason: Optional[str]) -> Optional[str]:
    """Validate a decision and return the cleaned rejection reason."""
    if decision not in VALID_DECISIONS:
        raise ValueError("Decision must be APPROVED or REJECTED.")

    if decision == DECISION_REJECTED:
        cleaned = (reason or "").strip()
        if len(cleaned) < MIN_REJECTION_REASON_LENGTH:
            raise ValueError(
                "A rejection reason of at least "
                f"{MIN_REJECTION_REASON_LENGTH} characters is required."
            )
        if len(cleaned) > MAX_REJECTION_REASON_LENGTH:
            raise ValueError(
                "The rejection reason must be "
                f"{MAX_REJECTION_REASON_LENGTH} characters or fewer."
            )
        return cleaned

    return None


async def get_listing(
    pool, *, listing_id: int, guild_id: int
) -> Optional[Dict[str, Any]]:
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            SELECT *
            FROM vehicle_listings
            WHERE id = $1
              AND guild_id = $2
            """,
            listing_id,
            str(guild_id),
        )
    return dict(row) if row is not None else None


async def get_listing_images(
    pool, *, listing_id: int, guild_id: int
) -> List[Dict[str, Any]]:
    """Evidence rows for a listing in one server only.

    The join on ``vehicle_listings.guild_id`` is the cross-server
    guard: staff in server B can never retrieve private screenshots
    for a listing submitted in server A, even with a valid listing ID.
    """
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT
                image.image_type,
                image.bucket_name,
                image.object_key,
                image.original_filename,
                image.content_type,
                image.file_size_bytes
            FROM vehicle_listing_images AS image
            JOIN vehicle_listings AS listing
                ON listing.id = image.listing_id
            WHERE image.listing_id = $1
              AND listing.guild_id = $2
            ORDER BY image.id
            """,
            listing_id,
            str(guild_id),
        )
    return [dict(row) for row in rows]


SUBMISSION_COOLDOWN_SECONDS = 60
MAX_PENDING_LISTINGS_PER_SELLER = 3


async def check_submission_limits(
    pool,
    *,
    guild_id: int,
    seller_discord_id: int,
    car_name: str,
    asking_price: int,
    cooldown_seconds: int = SUBMISSION_COOLDOWN_SECONDS,
    max_pending: int = MAX_PENDING_LISTINGS_PER_SELLER,
) -> Optional[str]:
    """Return a seller-facing block reason, or None if allowed.

    Enforces a per-seller submission cooldown, a pending-listing cap,
    and duplicate prevention (same seller, car name and asking price
    already pending/approved in this server).
    """
    async with pool.acquire() as connection:
        return await _check_submission_limits_conn(
            connection,
            guild_id=guild_id,
            seller_discord_id=seller_discord_id,
            car_name=car_name,
            asking_price=asking_price,
            cooldown_seconds=cooldown_seconds,
            max_pending=max_pending,
        )


async def _check_submission_limits_conn(
    connection,
    *,
    guild_id: int,
    seller_discord_id: int,
    car_name: str,
    asking_price: int,
    cooldown_seconds: int = SUBMISSION_COOLDOWN_SECONDS,
    max_pending: int = MAX_PENDING_LISTINGS_PER_SELLER,
) -> Optional[str]:
    if True:
        pending_count = await connection.fetchval(
            """
            SELECT COUNT(*) FROM vehicle_listings
            WHERE guild_id = $1 AND seller_discord_id = $2
              AND status = 'PENDING'
            """,
            str(guild_id),
            str(seller_discord_id),
        )
        if pending_count is not None and int(pending_count) >= max_pending:
            return (
                f"You already have {max_pending} vehicle listings "
                "waiting for staff review. Please wait for a decision "
                "before submitting another."
            )

        recent = await connection.fetchval(
            """
            SELECT COUNT(*) FROM vehicle_listings
            WHERE guild_id = $1 AND seller_discord_id = $2
              AND created_at > NOW() - ($3 || ' seconds')::interval
            """,
            str(guild_id),
            str(seller_discord_id),
            str(cooldown_seconds),
        )
        if recent:
            return (
                "Please wait a minute between vehicle submissions."
            )

        duplicate = await connection.fetchval(
            """
            SELECT id FROM vehicle_listings
            WHERE guild_id = $1 AND seller_discord_id = $2
              AND LOWER(car_name) = LOWER($3)
              AND asking_price = $4
              AND status IN ('PENDING', 'APPROVED')
            ORDER BY id LIMIT 1
            """,
            str(guild_id),
            str(seller_discord_id),
            car_name.strip(),
            asking_price,
        )
        if duplicate is not None:
            return (
                f"You already have an active listing for this car "
                f"(#{duplicate}) at the same asking price."
            )
    return None


async def list_pending_reviews(pool) -> List[Dict[str, Any]]:
    """Pending listings whose review buttons must be re-registered."""
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT id, guild_id, review_channel_id, review_message_id
            FROM vehicle_listings
            WHERE status = 'PENDING'
              AND review_message_id IS NOT NULL
            ORDER BY id
            """
        )
    return [dict(row) for row in rows]


async def get_channel_binding(
    pool, *, guild_id: int, channel_key: str
) -> Optional[str]:
    async with pool.acquire() as connection:
        value = await connection.fetchval(
            """
            SELECT discord_channel_id
            FROM server_channel_bindings
            WHERE guild_id = $1
              AND channel_key = $2
            """,
            str(guild_id),
            channel_key,
        )
    return str(value) if value is not None else None


async def record_message_ids(
    pool,
    *,
    listing_id: int,
    guild_id: int,
    review_channel_id: Optional[int] = None,
    review_message_id: Optional[int] = None,
    public_channel_id: Optional[int] = None,
    public_message_id: Optional[int] = None,
) -> None:
    """Store Discord message references, keeping existing values."""
    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE vehicle_listings
            SET
                review_channel_id =
                    COALESCE($3, review_channel_id),
                review_message_id =
                    COALESCE($4, review_message_id),
                public_channel_id =
                    COALESCE($5, public_channel_id),
                public_message_id =
                    COALESCE($6, public_message_id),
                updated_at = NOW()
            WHERE id = $1
              AND guild_id = $2
            """,
            listing_id,
            str(guild_id),
            str(review_channel_id) if review_channel_id else None,
            str(review_message_id) if review_message_id else None,
            str(public_channel_id) if public_channel_id else None,
            str(public_message_id) if public_message_id else None,
        )


async def decide_listing(
    pool,
    *,
    listing_id: int,
    guild_id: int,
    reviewer_discord_id: int,
    decision: str,
    reason: Optional[str] = None,
) -> DecisionOutcome:
    """Atomically approve or reject a PENDING vehicle listing.

    Raises ValueError for an invalid decision/reason. Database errors
    propagate to the caller; nothing is half-committed.
    """
    cleaned_reason = validate_decision(decision, reason)

    async with pool.acquire() as connection:
        async with connection.transaction():
            # Conditional update is the concurrency guard: only a
            # listing that is still PENDING can be claimed, and only
            # one simultaneous caller can win the row.
            row = await connection.fetchrow(
                """
                UPDATE vehicle_listings
                SET
                    status = $3,
                    reviewed_by_discord_id = $4,
                    reviewed_at = NOW(),
                    rejection_reason = $5,
                    updated_at = NOW()
                WHERE id = $1
                  AND guild_id = $2
                  AND status = 'PENDING'
                RETURNING *
                """,
                listing_id,
                str(guild_id),
                decision,
                str(reviewer_discord_id),
                cleaned_reason,
            )

            if row is None:
                existing = await connection.fetchrow(
                    """
                    SELECT *
                    FROM vehicle_listings
                    WHERE id = $1
                      AND guild_id = $2
                    """,
                    listing_id,
                    str(guild_id),
                )
                if existing is None:
                    return DecisionOutcome(outcome="not_found")
                return DecisionOutcome(
                    outcome="already_decided",
                    listing=dict(existing),
                )

            listing = dict(row)

            # The existing Neon table requires staff_discord_id; the
            # approval code also uses reviewer_discord_id. Populate
            # both with the same value so neither field is ever empty
            # or inconsistent.
            await connection.execute(
                """
                INSERT INTO vehicle_listing_reviews (
                    listing_id,
                    guild_id,
                    staff_discord_id,
                    reviewer_discord_id,
                    decision,
                    reason
                )
                VALUES ($1, $2, $3, $3, $4, $5)
                """,
                listing_id,
                str(guild_id),
                str(reviewer_discord_id),
                decision,
                cleaned_reason,
            )

            await insert_staff_audit(
                connection,
                guild_id=guild_id,
                actor_discord_id=reviewer_discord_id,
                action_key=f"VEHICLE_{decision}",
                target_type="VEHICLE_LISTING",
                target_id=listing_id,
                reason=cleaned_reason,
                details={
                    "previous_status": "PENDING",
                    "new_status": decision,
                    "seller_discord_id": str(
                        listing.get("seller_discord_id")
                    ),
                },
            )

            # Legacy staff_members carries status / staff_title /
            # appointed_by_discord_id / appointed_at alongside
            # is_active. Populate status and title, stamp
            # appointed_at on first record, and preserve the
            # existing title/appointment fields on later decisions.
            await connection.execute(
                """
                INSERT INTO staff_members (
                    guild_id,
                    discord_user_id,
                    is_active,
                    status,
                    staff_title,
                    appointed_at,
                    last_review_at
                )
                VALUES (
                    $1, $2, TRUE, 'ACTIVE', 'Vehicle Reviewer',
                    NOW(), NOW()
                )
                ON CONFLICT (guild_id, discord_user_id)
                DO UPDATE SET
                    is_active = TRUE,
                    status = 'ACTIVE',
                    staff_title = COALESCE(
                        staff_members.staff_title,
                        EXCLUDED.staff_title
                    ),
                    appointed_at = COALESCE(
                        staff_members.appointed_at,
                        EXCLUDED.appointed_at
                    ),
                    last_review_at = NOW(),
                    updated_at = NOW()
                """,
                str(guild_id),
                str(reviewer_discord_id),
            )

    if decision == DECISION_APPROVED:
        # 50 KAT approved-listing reward (idempotent).
        try:
            from kat_market.services.rewards import (
                award_approved_listing)
            await award_approved_listing(
                pool, guild_id=guild_id,
                user_discord_id=listing.get("seller_discord_id"),
                listing_id=listing_id)
        except Exception:
            logger.exception("Listing reward failed")
    logger.info(
        "[KAT] Vehicle listing %s %s by reviewer %s",
        listing_id,
        decision,
        reviewer_discord_id,
    )
    return DecisionOutcome(
        outcome="approved" if decision == DECISION_APPROVED else "rejected",
        listing=listing,
    )


async def create_vehicle_listing_atomic(
    pool,
    *,
    guild_id: int,
    seller_discord_id: int,
    car_name: str,
    state_price: int,
    asking_price: int,
    number_of_owners: int,
    submission_channel_id: Optional[int],
    review_channel_id: int,
    public_channel_id: int,
    images: List[Dict[str, Any]],
    catalogue_id: Optional[int] = None,
) -> int:
    """Create a listing + evidence atomically with submission limits.

    A transaction-level advisory lock scoped by (guild, seller)
    serialises concurrent submissions from the same seller, so the
    cooldown / pending-cap / duplicate checks and the insert cannot
    race. The transaction is short: image uploads and Discord calls
    happen outside it (before/after). Raises ValueError with a
    seller-facing message when a limit blocks the submission; the
    caller then cleans up the already-uploaded objects.
    """
    if state_price <= 0 or asking_price <= 0:
        raise ValueError("Prices must be positive numbers.")
    if number_of_owners < 1:
        raise ValueError("Number of previous owners must be at least 1.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.fetchval(
                "SELECT pg_advisory_xact_lock("
                "hashtextextended($1, 0))",
                f"kat:vehicle-submit:{guild_id}:{seller_discord_id}",
            )
            block = await _check_submission_limits_conn(
                connection,
                guild_id=guild_id,
                seller_discord_id=seller_discord_id,
                car_name=car_name,
                asking_price=asking_price,
            )
            if block:
                raise ValueError(block)
            listing_id = await connection.fetchval(
                """
                INSERT INTO vehicle_listings (
                    guild_id, seller_discord_id, car_name, state_price,
                    asking_price, number_of_owners, status,
                    submission_channel_id, review_channel_id,
                    public_channel_id, catalogue_id
                )
                VALUES ($1,$2,$3,$4,$5,$6,'PENDING',$7,$8,$9,$10)
                RETURNING id
                """,
                str(guild_id),
                str(seller_discord_id),
                car_name,
                state_price,
                asking_price,
                number_of_owners,
                str(submission_channel_id)
                if submission_channel_id is not None else None,
                str(review_channel_id),
                str(public_channel_id),
                catalogue_id,
            )
            await connection.executemany(
                """
                INSERT INTO vehicle_listing_images (
                    listing_id, image_type, bucket_name, object_key,
                    original_filename, content_type, file_size_bytes,
                    uploaded_by_discord_id
                )
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
                """,
                [
                    (
                        listing_id,
                        image["image_type"],
                        image["bucket_name"],
                        image["object_key"],
                        image["original_filename"],
                        image["content_type"],
                        image["file_size_bytes"],
                        str(seller_discord_id),
                    )
                    for image in images
                ],
            )
    return int(listing_id)
