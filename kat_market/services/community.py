"""Community Hub: donations, help, tickets, ads, my requests.

Donations are separate from KAT Coins, advertisement payments,
transaction fees and the Guarantee Fund. No banking details are
hardcoded; payment methods come from community_config.
"""

import re

from kat_market.services.audit import insert_staff_audit

DEFAULT_HELP = [
    ("getting-started", "Getting Started", "General",
     "Use /market to buy/sell, /community for help, tickets, "
     "events, donations and advertisements."),
    ("buying-selling", "Buying & Selling", "Marketplace",
     "Submit listings via /market. Staff verify before approval. "
     "Never pay outside a middleman deal."),
    ("cars", "Cars", "Marketplace",
     "Car listings need a car screenshot (public) and licence "
     "screenshot (private, staff only)."),
    ("skins", "Skins", "Marketplace",
     "Skin listings need name/ID, price and 1-10 screenshots."),
    ("properties", "Properties", "Marketplace",
     "Houses/apartments need property number, price, screenshots."),
    ("businesses", "Businesses", "Marketplace",
     "Businesses need exactly 10 days of private profit "
     "screenshots plus one public image."),
    ("middleman", "Middleman", "Safety",
     "Request a middleman for safer deals. One active deal per "
     "middleman. Confirm only after delivery."),
    ("security", "Security", "Safety",
     "Report scammers with /security report. Only staff-confirmed "
     "cases appear publicly."),
    ("coins", "KAT Coins", "Economy",
     "Earn daily coins, transfer, and spend in the shop. Coins "
     "are not real money and cannot be withdrawn."),
    ("events", "Events", "Community",
     "Browse and join approved events. Hosts fund prizes."),
    ("advertisements", "Advertisements", "Community",
     "Submit ads via /community advertise. Staff approval is "
     "required before publication."),
    ("donations", "Donations", "Community",
     "Donations are voluntary support, verified by staff. They "
     "do not generate KAT Coins."),
    ("errors", "Common Errors", "Support",
     "Check channel/role setup with /ops health (staff) and "
     "open a ticket if something fails."),
    ("contact-staff", "Contact Staff", "Support",
     "Create a support ticket via /community ticket."),
]

TICKET_CATEGORIES = [
    "General Support", "Marketplace", "Account/Profile",
    "Buying/Selling", "Middleman", "Transaction Dispute",
    "Donation/Payment", "Advertisement", "Events", "Partnership",
    "Scam Report", "Staff Appeal", "Technical Bug", "Other",
]

BLOCKED_URL = re.compile(
    r"(free[-_ ]?(nitro|robux|coins)|discord[-_ ]?gift|"
    r"steamcommunity\.[^/]*\.(ru|xyz|top)|bit\.ly|tinyurl)",
    re.IGNORECASE)


async def get_config(pool, *, guild_id):
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT * FROM community_config WHERE guild_id=$1",
            str(guild_id))
    return dict(row) if row else {}


async def set_config(pool, *, guild_id, actor_discord_id, **fields):
    allowed = {
        "donation_upi_id", "donation_note", "supporter_role_id",
        "advertisement_channel_id", "event_channel_id",
        "ticket_category_id",
    }
    updates = {k: v for k, v in fields.items()
               if k in allowed and v is not None}
    if not updates:
        raise ValueError("Nothing to update.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                "INSERT INTO community_config (guild_id) VALUES ($1) "
                "ON CONFLICT (guild_id) DO NOTHING", str(guild_id))
            for key, value in updates.items():
                await connection.execute(
                    f"UPDATE community_config SET {key}=$2, "
                    "updated_by_discord_id=$3, updated_at=NOW() "
                    "WHERE guild_id=$1",
                    str(guild_id), str(value),
                    str(actor_discord_id))
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key="COMMUNITY_CONFIG_UPDATED",
                target_type="COMMUNITY", target_id=guild_id,
                reason=",".join(sorted(updates)), details={})
    return True


async def submit_donation(
    pool, *, guild_id, donor_discord_id, amount,
    payment_reference, payment_method="UPI",
    proof_object_key=None, is_anonymous=False,
):
    if amount <= 0:
        raise ValueError("Donation amount must be positive.")
    if not payment_reference:
        raise ValueError("Payment reference is required.")
    async with pool.acquire() as connection:
        try:
            row = await connection.fetchrow(
                """
                INSERT INTO donations (
                    guild_id, donor_discord_id, amount,
                    payment_method, payment_reference,
                    proof_object_key, is_anonymous, status
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,
                          'PENDING_VERIFICATION') RETURNING *
                """,
                str(guild_id), str(donor_discord_id), amount,
                payment_method, payment_reference,
                proof_object_key, is_anonymous)
        except Exception as error:
            if "uq_donation_payment_reference" in str(error) or \
                    "duplicate" in str(error).lower():
                raise ValueError(
                    "That payment reference was already submitted.")
            raise
    return dict(row)


async def review_donation(
    pool, *, guild_id, donation_id, reviewer_discord_id, status,
    note=None,
):
    if status not in ("CONFIRMED", "REJECTED", "REFUNDED",
                      "CANCELLED"):
        raise ValueError("Invalid donation status.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE donations SET status=$3,
                    reviewed_by_discord_id=$4, review_note=$5,
                    updated_at=NOW()
                WHERE id=$1 AND guild_id=$2
                  AND status='PENDING_VERIFICATION'
                RETURNING *
                """,
                donation_id, str(guild_id), status,
                str(reviewer_discord_id), note)
            if row is None:
                raise ValueError(
                    "Donation not found or already reviewed.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=reviewer_discord_id,
                action_key=f"DONATION_{status}",
                target_type="DONATION", target_id=donation_id,
                reason=note, details={})
    return dict(row)


async def help_articles(pool, *, guild_id, query=None):
    async with pool.acquire() as connection:
        count = await connection.fetchval(
            "SELECT COUNT(*) FROM help_articles WHERE guild_id=$1",
            str(guild_id))
        if not count:
            for slug, title, category, body in DEFAULT_HELP:
                await connection.execute(
                    """
                    INSERT INTO help_articles (
                        guild_id, slug, title, category, body
                    ) VALUES ($1,$2,$3,$4,$5)
                    ON CONFLICT (guild_id, slug) DO NOTHING
                    """,
                    str(guild_id), slug, title, category, body)
        if query:
            rows = await connection.fetch(
                """
                SELECT * FROM help_articles WHERE guild_id=$1
                  AND (LOWER(title) LIKE $2 OR LOWER(body) LIKE $2
                       OR LOWER(category) LIKE $2)
                ORDER BY category, title
                """, str(guild_id), f"%{query.lower()}%")
        else:
            rows = await connection.fetch(
                "SELECT * FROM help_articles WHERE guild_id=$1 "
                "ORDER BY category, title", str(guild_id))
    return [dict(r) for r in rows]


async def upsert_help_article(
    pool, *, guild_id, actor_discord_id, slug, title, body,
    category="General",
):
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                INSERT INTO help_articles (
                    guild_id, slug, title, body, category,
                    updated_by_discord_id
                ) VALUES ($1,$2,$3,$4,$5,$6)
                ON CONFLICT (guild_id, slug) DO UPDATE SET
                    title=EXCLUDED.title, body=EXCLUDED.body,
                    category=EXCLUDED.category,
                    updated_by_discord_id=
                        EXCLUDED.updated_by_discord_id,
                    updated_at=NOW()
                RETURNING *
                """,
                str(guild_id), slug, title, body, category,
                str(actor_discord_id))
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key="HELP_ARTICLE_UPDATED",
                target_type="HELP_ARTICLE", target_id=slug,
                reason=title, details={})
    return dict(row)


async def submit_advertisement(
    pool, *, guild_id, advertiser_discord_id, category, title,
    description, destination_url=None, placement=None,
    contact_details=None, image_object_key=None,
):
    if destination_url and BLOCKED_URL.search(destination_url):
        raise ValueError(
            "That destination URL looks like a scam/phishing link "
            "and was blocked.")
    if destination_url and not destination_url.startswith(
            ("http://", "https://")):
        raise ValueError("Destination URL must start with http(s)://")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO advertisements (
                guild_id, advertiser_discord_id, category, title,
                description, destination_url, placement,
                contact_details, image_object_key, status
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,
                      'PENDING_REVIEW') RETURNING *
            """,
            str(guild_id), str(advertiser_discord_id), category,
            title, description, destination_url, placement,
            contact_details, image_object_key)
    return dict(row)


async def review_advertisement(
    pool, *, guild_id, advertisement_id, reviewer_discord_id,
    approve, sponsored=False,
):
    status = "APPROVED" if approve else "REJECTED"
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE advertisements SET status=$3,
                    is_sponsored=$5,
                    reviewed_by_discord_id=$4, updated_at=NOW()
                WHERE id=$1 AND guild_id=$2
                  AND status='PENDING_REVIEW'
                RETURNING *
                """,
                advertisement_id, str(guild_id), status,
                str(reviewer_discord_id), sponsored)
            if row is None:
                raise ValueError(
                    "Advertisement not found or already reviewed.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=reviewer_discord_id,
                action_key=f"ADVERTISEMENT_{status}",
                target_type="ADVERTISEMENT",
                target_id=advertisement_id, reason=None, details={})
    return dict(row)


async def my_requests(pool, *, guild_id, user_id):
    """Only the member's own records, guild-scoped."""
    async with pool.acquire() as connection:
        donations = await connection.fetch(
            "SELECT id, amount, status, created_at FROM donations "
            "WHERE guild_id=$1 AND donor_discord_id=$2 "
            "ORDER BY id DESC LIMIT 10",
            str(guild_id), str(user_id))
        ads = await connection.fetch(
            "SELECT id, title, status FROM advertisements "
            "WHERE guild_id=$1 AND advertiser_discord_id=$2 "
            "ORDER BY id DESC LIMIT 10",
            str(guild_id), str(user_id))
        tickets = await connection.fetch(
            "SELECT id, category, status FROM support_reports "
            "WHERE guild_id=$1 AND reporter_discord_id=$2 "
            "ORDER BY id DESC LIMIT 10",
            str(guild_id), str(user_id))
        supporter = await connection.fetchval(
            "SELECT COUNT(*) FROM donations WHERE guild_id=$1 "
            "AND donor_discord_id=$2 AND status='CONFIRMED'",
            str(guild_id), str(user_id))
    return {
        "donations": [dict(r) for r in donations],
        "advertisements": [dict(r) for r in ads],
        "tickets": [dict(r) for r in tickets],
        "confirmed_donations": int(supporter or 0),
    }
