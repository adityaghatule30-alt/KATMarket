"""Middleman + transaction service (Milestone E).

Assignment is atomic: the first eligible middleman to accept wins,
one active deal per middleman (DB partial unique index). Deal
completion requires buyer + seller + middleman + staff confirmation.
Financial models stay gated off; collateral is a liability record,
never revenue, and the bot never holds/transfers real money.
"""

import logging
from typing import Any, Dict, List, Optional

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.middleman")

GATED_FLAGS = [
    "real_money_trading", "middleman_fees", "deposit_deductions",
    "guarantee_fund", "contribution_20_percent", "deposit_10_90",
    "kat_coin_purchases", "kat_coin_withdrawal",
]


async def feature_enabled(pool, *, guild_id: int, flag_key: str) -> bool:
    async with pool.acquire() as connection:
        value = await connection.fetchval(
            "SELECT enabled FROM kat_feature_flags "
            "WHERE guild_id=$1 AND flag_key=$2",
            str(guild_id), flag_key)
    return bool(value)


async def apply_middleman(
    pool, *, guild_id: int, applicant_discord_id: int,
    character_screenshot_keys: List[str], phone_number: str,
    deposit_amount: int, deposit_proof_key: str,
) -> Dict[str, Any]:
    if len(character_screenshot_keys) != 3:
        raise ValueError("Exactly three character screenshots required.")
    if not phone_number or len(phone_number.strip()) < 7:
        raise ValueError("A contact phone number is required.")
    if deposit_amount is None or deposit_amount < 0:
        raise ValueError("Deposit amount must be zero or more.")
    if not deposit_proof_key:
        raise ValueError("Deposit proof screenshot is required.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            pending = await connection.fetchval(
                """
                SELECT id FROM middleman_applications
                WHERE guild_id=$1 AND applicant_discord_id=$2
                  AND status='PENDING' LIMIT 1
                """, str(guild_id), str(applicant_discord_id))
            if pending is not None:
                raise ValueError("You already have a pending application.")
            import json
            row = await connection.fetchrow(
                """
                INSERT INTO middleman_applications (
                    guild_id, applicant_discord_id,
                    character_screenshot_keys, phone_number,
                    deposit_amount, deposit_proof_key
                ) VALUES ($1,$2,$3::jsonb,$4,$5,$6) RETURNING *
                """,
                str(guild_id), str(applicant_discord_id),
                json.dumps(character_screenshot_keys),
                phone_number.strip(), deposit_amount, deposit_proof_key)
    return dict(row)


async def decide_application(
    pool, *, guild_id: int, application_id: int,
    staff_discord_id: int, approve: bool, reason: str,
) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        async with connection.transaction():
            app = await connection.fetchrow(
                """
                SELECT * FROM middleman_applications
                WHERE id=$1 AND guild_id=$2 FOR UPDATE
                """, application_id, str(guild_id))
            if app is None:
                raise ValueError("Application not found in this server.")
            if app["status"] != "PENDING":
                raise ValueError("Application already decided.")
            status = "APPROVED" if approve else "REJECTED"
            row = await connection.fetchrow(
                """
                UPDATE middleman_applications SET status=$2,
                    decided_by_discord_id=$3, decision_reason=$4
                WHERE id=$1 RETURNING *
                """,
                application_id, status, str(staff_discord_id), reason)
            if approve:
                await connection.execute(
                    """
                    INSERT INTO middlemen (guild_id, discord_user_id)
                    VALUES ($1,$2)
                    ON CONFLICT (guild_id, discord_user_id)
                    DO UPDATE SET is_suspended=FALSE
                    """,
                    str(guild_id), app["applicant_discord_id"])
                if app["deposit_amount"]:
                    await connection.execute(
                        """
                        INSERT INTO collateral_ledger (
                            guild_id, middleman_discord_id, amount,
                            entry_type, note, created_by_discord_id
                        ) VALUES ($1,$2,$3,'DEPOSIT_RECORDED',
                            'Collateral liability recorded on approval',
                            $4)
                        """,
                        str(guild_id), app["applicant_discord_id"],
                        int(app["deposit_amount"]),
                        str(staff_discord_id))
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key=f"MIDDLEMAN_APPLICATION_{status}",
                target_type="MIDDLEMAN_APPLICATION",
                target_id=application_id, reason=reason, details={})
    return dict(row)


async def set_availability(
    pool, *, guild_id: int, user_discord_id: int, available: bool
) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            UPDATE middlemen SET is_available=$3
            WHERE guild_id=$1 AND discord_user_id=$2
              AND is_suspended=FALSE
            RETURNING *
            """,
            str(guild_id), str(user_discord_id), available)
    if row is None:
        raise ValueError(
            "You are not an approved (unsuspended) middleman.")
    return dict(row)


async def suspend_middleman(
    pool, *, guild_id: int, user_discord_id: int,
    staff_discord_id: int, suspended: bool, reason: str,
) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE middlemen SET is_suspended=$3,
                    is_available=CASE WHEN $3 THEN FALSE
                                      ELSE is_available END
                WHERE guild_id=$1 AND discord_user_id=$2
                RETURNING *
                """,
                str(guild_id), str(user_discord_id), suspended)
            if row is None:
                raise ValueError("Middleman not found.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key="MIDDLEMAN_SUSPENDED" if suspended
                else "MIDDLEMAN_UNSUSPENDED",
                target_type="MIDDLEMAN", target_id=user_discord_id,
                reason=reason, details={})
    return dict(row)


async def request_deal(
    pool, *, guild_id: int, buyer_discord_id: int,
    seller_discord_id: int, amount: Optional[int] = None,
    category: Optional[str] = None, listing_id: Optional[int] = None,
) -> Dict[str, Any]:
    if int(buyer_discord_id) == int(seller_discord_id):
        raise ValueError("Buyer and seller must be different people.")
    if amount is not None and amount <= 0:
        raise ValueError("Amount must be positive.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            if listing_id is not None:
                # Validate listing from DB; never trust buyer seller.
                if (category or "").upper() in ("CAR", "CARS", "VEHICLE"):
                    listing = await connection.fetchrow(
                        "SELECT seller_discord_id, status, asking_price "
                        "FROM vehicle_listings WHERE id=$1 AND guild_id=$2",
                        listing_id, str(guild_id))
                    category = "CAR"
                else:
                    listing = await connection.fetchrow(
                        "SELECT seller_discord_id, status, asking_price, "
                        "category FROM marketplace_listings "
                        "WHERE id=$1 AND guild_id=$2",
                        listing_id, str(guild_id))
                    if listing is not None:
                        category = listing["category"]
                if listing is None:
                    raise ValueError(
                        "Listing not found in this server.")
                if str(listing["seller_discord_id"]) != str(
                        seller_discord_id):
                    raise ValueError(
                        "Seller does not own that listing.")
                if listing["status"] not in ("APPROVED", "PENDING"):
                    raise ValueError(
                        "Listing is not eligible for a transaction.")
                if amount is None:
                    amount = int(listing["asking_price"])
            row = await connection.fetchrow(
                """
                INSERT INTO deals (
                    guild_id, buyer_discord_id, seller_discord_id,
                    category, listing_id, amount
                ) VALUES ($1,$2,$3,$4,$5,$6) RETURNING *
                """,
                str(guild_id), str(buyer_discord_id),
                str(seller_discord_id), category, listing_id, amount)
            await connection.execute(
                """
                INSERT INTO deal_history (
                    deal_id, actor_discord_id, action_key
                ) VALUES ($1,$2,'DEAL_REQUESTED')
                """, row["id"], str(buyer_discord_id))
    return dict(row)


async def offer_deal(pool, *, guild_id: int, deal_id: int):
    """Offer to the next eligible available middleman."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            deal = await connection.fetchrow(
                "SELECT * FROM deals WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", deal_id, str(guild_id))
            if deal is None:
                raise ValueError("Deal not found in this server.")
            if deal["status"] not in ("REQUESTED", "OFFERED"):
                raise ValueError("Deal is no longer open for offers.")
            await connection.execute(
                """
                UPDATE deal_offers SET status='EXPIRED'
                WHERE deal_id=$1 AND status='PENDING'
                  AND expires_at <= NOW()
                """, deal_id)
            candidate = await connection.fetchrow(
                """
                SELECT mm.discord_user_id FROM middlemen AS mm
                WHERE mm.guild_id=$1 AND mm.is_available=TRUE
                  AND mm.is_suspended=FALSE
                  AND mm.discord_user_id NOT IN ($2,$3)
                  AND (SELECT COUNT(*) FROM deals AS active
                       WHERE active.guild_id=mm.guild_id
                         AND active.middleman_discord_id=
                             mm.discord_user_id
                         AND active.status IN
                             ('ASSIGNED','DISPUTED'))
                      < mm.capacity
                  AND NOT EXISTS (
                      SELECT 1 FROM deal_offers AS prior
                      WHERE prior.deal_id=$4
                        AND prior.middleman_discord_id=
                            mm.discord_user_id)
                ORDER BY mm.approved_at LIMIT 1
                """,
                str(guild_id), deal["buyer_discord_id"],
                deal["seller_discord_id"], deal_id)
            if candidate is None:
                return None
            offer = await connection.fetchrow(
                """
                INSERT INTO deal_offers (
                    deal_id, guild_id, middleman_discord_id
                ) VALUES ($1,$2,$3) RETURNING *
                """,
                deal_id, str(guild_id), candidate["discord_user_id"])
            await connection.execute(
                "UPDATE deals SET status='OFFERED', updated_at=NOW() "
                "WHERE id=$1", deal_id)
    return dict(offer)


async def accept_offer(
    pool, *, guild_id: int, deal_id: int, middleman_discord_id: int
) -> Dict[str, Any]:
    """Atomic assignment: first eligible middleman wins."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            deal = await connection.fetchrow(
                "SELECT * FROM deals WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", deal_id, str(guild_id))
            if deal is None:
                raise ValueError("Deal not found in this server.")
            if deal["status"] not in ("REQUESTED", "OFFERED"):
                raise ValueError("Deal already assigned or closed.")
            eligible = await connection.fetchrow(
                """
                SELECT * FROM middlemen
                WHERE guild_id=$1 AND discord_user_id=$2
                  AND is_available=TRUE AND is_suspended=FALSE
                """, str(guild_id), str(middleman_discord_id))
            if eligible is None:
                raise ValueError(
                    "You are not an available approved middleman.")
            if str(middleman_discord_id) in (
                    deal["buyer_discord_id"],
                    deal["seller_discord_id"]):
                raise ValueError(
                    "Buyer/seller cannot middleman their own deal.")
            offer = await connection.fetchrow(
                """
                SELECT * FROM deal_offers
                WHERE deal_id=$1 AND guild_id=$2
                  AND middleman_discord_id=$3
                  AND status='PENDING' AND expires_at > NOW()
                FOR UPDATE
                """,
                deal_id, str(guild_id), str(middleman_discord_id))
            if offer is None:
                raise ValueError(
                    "No pending unexpired offer for you on this deal.")
            try:
                row = await connection.fetchrow(
                    """
                    UPDATE deals SET status='ASSIGNED',
                        middleman_discord_id=$3, updated_at=NOW()
                    WHERE id=$1 AND guild_id=$2
                      AND status IN ('REQUESTED','OFFERED')
                    RETURNING *
                    """,
                    deal_id, str(guild_id), str(middleman_discord_id))
            except Exception as error:
                raise ValueError(
                    "You already have an active deal.") from error
            if row is None:
                raise ValueError("Deal already assigned or closed.")
            await connection.execute(
                """
                UPDATE deal_offers SET status='ACCEPTED'
                WHERE deal_id=$1 AND middleman_discord_id=$2
                  AND status='PENDING'
                """, deal_id, str(middleman_discord_id))
            await connection.execute(
                """
                INSERT INTO deal_history (
                    deal_id, actor_discord_id, action_key
                ) VALUES ($1,$2,'MIDDLEMAN_ASSIGNED')
                """, deal_id, str(middleman_discord_id))
    return dict(row)


async def record_ticket_channel(
    pool, *, guild_id: int, deal_id: int, channel_id: int
):
    async with pool.acquire() as connection:
        await connection.execute(
            "UPDATE deals SET ticket_channel_id=$3, updated_at=NOW() "
            "WHERE id=$1 AND guild_id=$2",
            deal_id, str(guild_id), str(channel_id))


async def confirm_deal(
    pool, *, guild_id: int, deal_id: int, actor_discord_id: int,
    role: str,
) -> Dict[str, Any]:
    """role: buyer|seller|middleman|staff. All four complete it."""
    columns = {
        "buyer": "buyer_confirmed_at",
        "seller": "seller_confirmed_at",
        "middleman": "middleman_confirmed_at",
        "staff": "staff_confirmed_at",
    }
    if role not in columns:
        raise ValueError("Unknown confirmation role.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            deal = await connection.fetchrow(
                "SELECT * FROM deals WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", deal_id, str(guild_id))
            if deal is None:
                raise ValueError("Deal not found in this server.")
            if deal["status"] != "ASSIGNED":
                raise ValueError("Deal is not active.")
            expected = {
                "buyer": deal["buyer_discord_id"],
                "seller": deal["seller_discord_id"],
                "middleman": deal["middleman_discord_id"],
            }
            if role in expected and str(actor_discord_id) != str(
                    expected[role]):
                raise ValueError(f"Only the deal's {role} can confirm.")
            row = await connection.fetchrow(
                f"""
                UPDATE deals SET {columns[role]}=NOW(),
                    updated_at=NOW()
                WHERE id=$1 RETURNING *
                """, deal_id)
            await connection.execute(
                """
                INSERT INTO deal_history (
                    deal_id, actor_discord_id, action_key
                ) VALUES ($1,$2,$3)
                """,
                deal_id, str(actor_discord_id),
                f"CONFIRMED_BY_{role.upper()}")
            if all(row[c] is not None for c in columns.values()):
                row = await connection.fetchrow(
                    """
                    UPDATE deals SET status='COMPLETED',
                        completed_at=NOW(), updated_at=NOW()
                    WHERE id=$1 RETURNING *
                    """, deal_id)
                if row["listing_id"] and row["category"]:
                    if not row["amount"] or int(row["amount"]) <= 0:
                        raise ValueError(
                            "Verified sold price must be positive.")
                    await connection.execute(
                        """
                        INSERT INTO listing_sale_records (
                            guild_id, category, listing_id,
                            seller_discord_id, buyer_discord_id,
                            sold_price, verified, status,
                            marked_by_discord_id, confirmed_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,TRUE,'VERIFIED',
                                  $7,NOW())
                        ON CONFLICT DO NOTHING
                        """,
                        str(guild_id), row["category"],
                        row["listing_id"], row["seller_discord_id"],
                        row["buyer_discord_id"], int(row["amount"]),
                        str(actor_discord_id))
                    if row["category"] == "CAR":
                        await connection.execute(
                            "UPDATE vehicle_listings SET "
                            "status='SOLD', sold_price=$3, "
                            "sale_verified=TRUE, updated_at=NOW() "
                            "WHERE id=$1 AND guild_id=$2",
                            row["listing_id"], str(guild_id),
                            int(row["amount"]))
                    else:
                        await connection.execute(
                            "UPDATE marketplace_listings SET "
                            "status='SOLD', sold_price=$3, "
                            "sale_verified=TRUE, updated_at=NOW() "
                            "WHERE id=$1 AND guild_id=$2",
                            row["listing_id"], str(guild_id),
                            int(row["amount"]))
    return dict(row)


async def dispute_deal(
    pool, *, guild_id: int, deal_id: int, actor_discord_id: int,
    reason: str,
) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        async with connection.transaction():
            deal = await connection.fetchrow(
                "SELECT * FROM deals WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", deal_id, str(guild_id))
            if deal is None:
                raise ValueError("Deal not found in this server.")
            participants = {
                deal["buyer_discord_id"], deal["seller_discord_id"],
                deal["middleman_discord_id"]}
            if str(actor_discord_id) not in participants:
                raise ValueError("Only deal participants can dispute.")
            if deal["status"] != "ASSIGNED":
                raise ValueError("Only an active deal can be disputed.")
            row = await connection.fetchrow(
                """
                UPDATE deals SET status='DISPUTED',
                    dispute_reason=$3, updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 RETURNING *
                """, deal_id, str(guild_id), reason)
            await connection.execute(
                """
                INSERT INTO deal_history (
                    deal_id, actor_discord_id, action_key, note
                ) VALUES ($1,$2,'DEAL_DISPUTED',$3)
                """, deal_id, str(actor_discord_id), reason)
    return dict(row)


async def cancel_deal(
    pool, *, guild_id: int, deal_id: int, actor_discord_id: int,
    reason: str, staff: bool = False,
) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        async with connection.transaction():
            deal = await connection.fetchrow(
                "SELECT * FROM deals WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", deal_id, str(guild_id))
            if deal is None:
                raise ValueError("Deal not found in this server.")
            if not staff and str(actor_discord_id) not in {
                    deal["buyer_discord_id"],
                    deal["seller_discord_id"]}:
                raise ValueError("Only buyer/seller or staff can cancel.")
            if deal["status"] in ("COMPLETED", "CANCELLED"):
                raise ValueError("Deal is already closed.")
            row = await connection.fetchrow(
                """
                UPDATE deals SET status='CANCELLED', updated_at=NOW()
                WHERE id=$1 RETURNING *
                """, deal_id)
            await connection.execute(
                """
                INSERT INTO deal_history (
                    deal_id, actor_discord_id, action_key, note
                ) VALUES ($1,$2,'DEAL_CANCELLED',$3)
                """, deal_id, str(actor_discord_id), reason)
    return dict(row)


async def deal_history(pool, *, guild_id: int, deal_id: int):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT history.* FROM deal_history AS history
            JOIN deals ON deals.id=history.deal_id
            WHERE history.deal_id=$1 AND deals.guild_id=$2
            ORDER BY history.id
            """, deal_id, str(guild_id))
    return [dict(r) for r in rows]
