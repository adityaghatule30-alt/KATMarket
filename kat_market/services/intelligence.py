"""Grand Mobile intelligence + vehicles (V57 Stage 1).

Collection adapters (YouTube/VK/Telegram/Discord/RSS) are
config-gated and NOT enabled here; this module is the
review/publish core. Leaks/unverified never auto-publish.
"""
import hashlib
import os

CATEGORIES = (
    "Official News", "Game Updates", "Leaks", "Spoilers",
    "Events", "Vehicles", "Economy Changes", "State Prices",
    "Promo Codes", "Bugs and Fixes",
    "Community Discoveries")
REVIEW_REQUIRED = {"Leaks", "Spoilers"}


def cloudflare_ai_configured() -> bool:
    return bool(os.getenv("CLOUDFLARE_ACCOUNT_ID")
                and os.getenv("CLOUDFLARE_API_TOKEN"))


def embedding_model() -> str:
    return os.getenv("KAT_EMBEDDING_MODEL",
                     "@cf/google/embeddinggemma-2")


async def add_news(pool, *, title, summary=None,
                   category="Official News", source_url=None,
                   verification_status="UNVERIFIED",
                   media_object_key=None):
    if category not in CATEGORIES:
        raise ValueError("Unknown news category.")
    digest = hashlib.sha256(
        (title + "|" + (source_url or "")).encode()
    ).hexdigest()
    auto = (verification_status in ("OFFICIAL", "CONFIRMED")
            and category not in REVIEW_REQUIRED)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO news_items (category,title,summary,"
            "source_url,media_object_key,verification_status,"
            "content_hash,is_published) VALUES "
            "($1,$2,$3,$4,$5,$6,$7,$8) "
            "ON CONFLICT (content_hash) DO NOTHING RETURNING *",
            category, title, summary, source_url,
            media_object_key, verification_status, digest, auto)
    return dict(row) if row else None  # None = duplicate


async def review_news(pool, *, news_id, reviewer_id,
                      approve: bool):
    status = "CONFIRMED" if approve else "REJECTED"
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE news_items SET verification_status=$2,"
            "is_published=$3,reviewed_by_discord_id=$4 "
            "WHERE id=$1 RETURNING *",
            news_id, status, approve, str(reviewer_id))
    return dict(row) if row else None


async def published_news(pool, limit=10):
    rows = await pool.fetch(
        "SELECT * FROM news_items WHERE is_published=TRUE "
        "ORDER BY created_at DESC LIMIT $1", limit)
    return [dict(r) for r in rows]


async def add_vehicle(pool, *, name, category=None,
                      game_server=None, state_price=None):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO vehicles (name,category,game_server,"
            "state_price) VALUES ($1,$2,$3,$4) RETURNING *",
            name, category, game_server, state_price)
    return dict(row)


async def search_vehicles_by_name(pool, query, limit=10):
    rows = await pool.fetch(
        "SELECT * FROM vehicles WHERE status='ACTIVE' AND "
        "name ILIKE $1 ORDER BY name LIMIT $2",
        f"%{query}%", limit)
    return [dict(r) for r in rows]


async def visual_search_status(pool):
    """Honest state: embeddings need Cloudflare config."""
    count = await pool.fetchval(
        "SELECT COUNT(*) FROM vehicle_images "
        "WHERE embedding IS NOT NULL")
    return {
        "cloudflare_configured": cloudflare_ai_configured(),
        "embedding_model": embedding_model(),
        "embedded_images": count,
        "ready": cloudflare_ai_configured() and count > 0,
    }
