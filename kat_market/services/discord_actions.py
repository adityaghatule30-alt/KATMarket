"""Durable retry queue for Discord side effects.

Database decisions commit first; Discord edits, deletions and seller
DMs are recorded here as actions with a unique ``dedupe_key`` so they
can be retried after failures or bot restarts without recording a
second decision and without sending duplicate DMs:

* enqueueing an action that is already DONE is a no-op;
* enqueueing a FAILED/PENDING action makes it due again;
* claiming is an atomic conditional update, so two workers (or a
  button click racing the background loop) cannot process the same
  action at once -- this is what keeps public/staff message recovery
  from posting duplicates;
* failures back off exponentially and stay visible for staff
  reconciliation instead of being silently dropped.

Delivery guarantee: at-least-once, NOT exactly-once. Dedupe keys and
atomic claiming prevent duplicates in normal operation, including
across restarts, but a crash after Discord accepts a DM/edit and
before the queue row is marked DONE can cause one repeat on retry.
Discord provides no idempotency key for DMs, so exactly-once cannot
be guaranteed; delivery metadata (message ID + timestamp) is
recorded when Discord returns it.
"""

import json
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("kat_market.discord_actions")

ACTION_PUBLIC_UPDATE = "PUBLIC_UPDATE"
ACTION_PUBLIC_DELETE = "PUBLIC_DELETE"
ACTION_REVIEW_UPDATE = "REVIEW_UPDATE"
ACTION_SELLER_DM = "SELLER_DM"

MAX_ATTEMPTS = 8


def backoff_seconds(attempts: int) -> int:
    """Exponential backoff capped at one hour."""
    return min(60 * (2 ** max(attempts - 1, 0)), 3600)


async def enqueue_action(
    pool,
    *,
    guild_id: int,
    listing_id: int,
    action_type: str,
    dedupe_key: str,
    payload: Optional[Dict[str, Any]] = None,
    manual_retry: bool = False,
) -> Optional[Dict[str, Any]]:
    """Queue an action idempotently; returns the queue row.

    ``manual_retry`` (authorised staff reconciliation) resets the
    attempt counter of a FAILED action so exhausted retries can run
    again; ``total_attempts`` keeps the full history visible. DONE
    actions are never reset or resent.
    """
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO discord_action_queue (
                guild_id, listing_id, action_type, dedupe_key, payload
            )
            VALUES ($1, $2, $3, $4, $5::jsonb)
            ON CONFLICT (dedupe_key)
            DO UPDATE SET
                payload = EXCLUDED.payload,
                status = CASE
                    WHEN discord_action_queue.status = 'DONE'
                        THEN 'DONE'
                    ELSE 'PENDING'
                END,
                next_attempt_at = CASE
                    WHEN discord_action_queue.status = 'DONE'
                        THEN discord_action_queue.next_attempt_at
                    ELSE NOW()
                END,
                attempts = CASE
                    WHEN $6 AND discord_action_queue.status = 'FAILED'
                        THEN 0
                    ELSE discord_action_queue.attempts
                END,
                updated_at = NOW()
            RETURNING *
            """,
            str(guild_id),
            listing_id,
            action_type,
            dedupe_key,
            json.dumps(payload or {}),
            manual_retry,
        )
    return dict(row) if row is not None else None


async def claim_due_actions(
    pool,
    *,
    limit: int = 20,
    listing_id: Optional[int] = None,
    guild_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Atomically claim due actions for processing.

    Listing/guild filters and the maximum-attempt condition apply to
    BOTH branches (due pending/failed and expired processing locks),
    so reconciliation for one listing/server can never claim another
    listing's actions.
    """
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            UPDATE discord_action_queue
            SET status = 'PROCESSING',
                attempts = attempts + 1,
                total_attempts = total_attempts + 1,
                locked_at = NOW(),
                updated_at = NOW()
            WHERE id IN (
                SELECT id FROM discord_action_queue
                WHERE attempts < $2
                  AND ($3::bigint IS NULL OR listing_id = $3)
                  AND ($4::varchar IS NULL OR guild_id = $4)
                  AND (
                        (
                            status IN ('PENDING', 'FAILED')
                            AND next_attempt_at <= NOW()
                        )
                        OR (
                            status = 'PROCESSING'
                            AND locked_at
                                < NOW() - INTERVAL '10 minutes'
                        )
                      )
                ORDER BY next_attempt_at, id
                LIMIT $1
                FOR UPDATE SKIP LOCKED
            )
            RETURNING *
            """,
            limit,
            MAX_ATTEMPTS,
            listing_id,
            str(guild_id) if guild_id is not None else None,
        )
    return [dict(row) for row in rows]


async def mark_action_done(
    pool,
    *,
    action_id: int,
    delivery_message_id: Optional[int] = None,
) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE discord_action_queue
            SET status = 'DONE', last_error = NULL,
                locked_at = NULL, updated_at = NOW(),
                delivered_at = NOW(),
                delivery_message_id = COALESCE($2, delivery_message_id)
            WHERE id = $1
            """,
            action_id,
            str(delivery_message_id)
            if delivery_message_id is not None
            else None,
        )


async def mark_action_failed(
    pool, *, action_id: int, attempts: int, error: str
) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE discord_action_queue
            SET status = 'FAILED',
                last_error = $2,
                locked_at = NULL,
                next_attempt_at =
                    NOW() + ($3 || ' seconds')::interval,
                updated_at = NOW()
            WHERE id = $1
            """,
            action_id,
            str(error)[:500],
            str(backoff_seconds(attempts)),
        )


async def list_listing_actions(
    pool, *, listing_id: int, guild_id: int
) -> List[Dict[str, Any]]:
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT * FROM discord_action_queue
            WHERE listing_id = $1 AND guild_id = $2
            ORDER BY id
            """,
            listing_id,
            str(guild_id),
        )
    return [dict(row) for row in rows]
