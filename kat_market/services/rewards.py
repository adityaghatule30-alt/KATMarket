"""Contribution rewards (V40): 100 catalogue / 50 listing.

Idempotent via ledger keys — duplicate approval clicks,
retries and restarts can never double-pay.
"""

CATALOGUE_REWARD = 100
LISTING_REWARD = 50


async def award_catalogue_contribution(
        pool, *, guild_id, user_discord_id, catalogue_id):
    from kat_market.services.economy import credit
    _row, applied = await credit(
        pool, guild_id=guild_id, user_discord_id=user_discord_id,
        amount=CATALOGUE_REWARD,
        entry_type="VEHICLE_CATALOGUE_CONTRIBUTION_REWARD",
        idempotency_key=f"catalogue-reward:{catalogue_id}",
        note=f"Vehicle catalogue contribution {catalogue_id}")
    return applied


async def award_approved_listing(
        pool, *, guild_id, user_discord_id, listing_id):
    from kat_market.services.economy import credit
    _row, applied = await credit(
        pool, guild_id=guild_id, user_discord_id=user_discord_id,
        amount=LISTING_REWARD,
        entry_type="APPROVED_CAR_LISTING_REWARD",
        idempotency_key=f"listing-reward:{listing_id}",
        note=f"Approved car listing {listing_id}")
    return applied
