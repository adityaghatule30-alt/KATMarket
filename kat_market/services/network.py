"""KAT Network: cross-server marketplace syndication (V15).

One original listing, many destination publications (read-only
mirrors). Only approved public fields enter a snapshot; private
evidence, licence screenshots, phone/payment data and staff records
never leave the origin guild. Syndication is opt-in per guild AND
per seller, queued durably, idempotent, and loop-proof: a
publication can never become a new source listing.
"""

import json
from typing import Any, Dict, List, Optional

CATEGORIES = ("CAR", "SKIN", "PROPERTY", "BUSINESS", "OTHER")
# marketplace_listings categories map 1:1 except vehicles.
PRIVATE_DETAIL_KEYS = {
    "licence", "license", "phone", "payment", "evidence",
    "object_key", "bucket", "url", "rejection_reason", "audit",
    "profit", "screenshot",
}


def public_id(source_table: str, listing_id: int) -> str:
    prefix = "KAT-VEH" if source_table == "VEHICLE" else "KAT-MKT"
    return f"{prefix}-{int(listing_id):06d}"


def _clean_details(details: Any) -> Dict[str, Any]:
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except ValueError:
            return {}
    if not isinstance(details, dict):
        return {}
    clean = {}
    for key, value in details.items():
        lowered = str(key).lower()
        if any(bad in lowered for bad in PRIVATE_DETAIL_KEYS):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[str(key)[:60]] = value
    return clean


async def _audit(conn, guild_id, actor_id, action, details=None):
    await conn.execute(
        "INSERT INTO network_audit_logs (guild_id, "
        "actor_discord_id, action_key, details) "
        "VALUES ($1,$2,$3,$4::jsonb)",
        str(guild_id) if guild_id else None,
        str(actor_id) if actor_id else None, action,
        json.dumps(details or {}))


# --- Membership -----------------------------------------------------

async def request_join(pool, *, guild_id: int, actor_discord_id: int,
                       accept_terms: bool) -> Dict[str, Any]:
    if not accept_terms:
        raise ValueError("Network terms must be accepted.")
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO network_servers (guild_id, status,
                    terms_accepted_by_discord_id,
                    terms_accepted_at, joined_at)
                VALUES ($1,'PENDING_APPROVAL',$2,NOW(),NOW())
                ON CONFLICT (guild_id) DO UPDATE SET
                    status = CASE
                        WHEN network_servers.status = 'ACTIVE'
                        THEN 'ACTIVE' ELSE 'PENDING_APPROVAL' END,
                    terms_accepted_by_discord_id = $2,
                    terms_accepted_at = NOW(), left_at = NULL,
                    updated_at = NOW()
                RETURNING *
                """, str(guild_id), str(actor_discord_id))
            await conn.execute(
                "INSERT INTO network_server_settings (guild_id) "
                "VALUES ($1) ON CONFLICT (guild_id) DO NOTHING",
                str(guild_id))
            await _audit(conn, guild_id, actor_discord_id,
                         "NETWORK_JOIN_REQUESTED")
    return dict(row)


async def approve_member(pool, *, guild_id: int,
                         actor_discord_id: int) -> None:
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE network_servers SET status='ACTIVE', "
                "approved_by_discord_id=$2, updated_at=NOW() "
                "WHERE guild_id=$1",
                str(guild_id), str(actor_discord_id))
            await _audit(conn, guild_id, actor_discord_id,
                         "NETWORK_APPROVED")


async def suspend_member(pool, *, guild_id: int,
                         actor_discord_id: int) -> None:
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE network_servers SET status='SUSPENDED', "
                "updated_at=NOW() WHERE guild_id=$1", str(guild_id))
            await _audit(conn, guild_id, actor_discord_id,
                         "NETWORK_SUSPENDED")


async def leave_network(pool, *, guild_id: int,
                        actor_discord_id: int) -> None:
    """Leave: stop future syndication, queue takedown of this
    guild's outgoing publications, preserve history."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE network_servers SET status='LEFT', "
                "left_at=NOW(), updated_at=NOW() WHERE guild_id=$1",
                str(guild_id))
            pubs = await conn.fetch(
                """
                SELECT p.id, p.destination_guild_id, p.snapshot_id,
                       s.version
                FROM network_listing_publications p
                JOIN network_listing_snapshots s
                    ON s.id = p.snapshot_id
                WHERE s.origin_guild_id = $1
                  AND p.status IN ('PUBLISHED','PENDING',
                                   'PENDING_REVIEW')
                """, str(guild_id))
            for pub in pubs:
                await _queue_job(
                    conn, action="REMOVE_PUBLICATION",
                    source_guild_id=guild_id,
                    destination_guild_id=int(
                        pub["destination_guild_id"]),
                    snapshot_id=pub["snapshot_id"],
                    publication_id=pub["id"],
                    version=pub["version"],
                    key=f"leave:{pub['id']}:{pub['version']}")
            await _audit(conn, guild_id, actor_discord_id,
                         "NETWORK_LEFT")


async def get_membership(pool, guild_id: int) -> Optional[Dict]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM network_servers WHERE guild_id=$1",
            str(guild_id))
    return dict(row) if row else None


async def update_settings(pool, *, guild_id: int,
                          actor_discord_id: int,
                          publish_mode: Optional[str] = None,
                          receive_mode: Optional[str] = None,
                          publish_categories: Optional[List[str]] = None,
                          receive_categories: Optional[List[str]] = None,
                          trusted_only: Optional[bool] = None
                          ) -> Dict[str, Any]:
    for mode in (publish_mode, receive_mode):
        if mode is not None and mode not in (
                "AUTO", "MANUAL", "REVIEW", "OFF"):
            raise ValueError("Invalid mode.")
    for cats in (publish_categories, receive_categories):
        if cats is not None and any(
                c not in CATEGORIES for c in cats):
            raise ValueError("Invalid category.")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO network_server_settings (guild_id,
                publish_mode, receive_mode, publish_categories,
                receive_categories, trusted_only,
                updated_by_discord_id)
            VALUES ($1, COALESCE($2,'OFF'), COALESCE($3,'OFF'),
                    COALESCE($4::jsonb,'[]'::jsonb),
                    COALESCE($5::jsonb,'[]'::jsonb),
                    COALESCE($6,FALSE), $7)
            ON CONFLICT (guild_id) DO UPDATE SET
                publish_mode = COALESCE($2,
                    network_server_settings.publish_mode),
                receive_mode = COALESCE($3,
                    network_server_settings.receive_mode),
                publish_categories = COALESCE($4::jsonb,
                    network_server_settings.publish_categories),
                receive_categories = COALESCE($5::jsonb,
                    network_server_settings.receive_categories),
                trusted_only = COALESCE($6,
                    network_server_settings.trusted_only),
                updated_by_discord_id = $7, updated_at = NOW()
            RETURNING *
            """,
            str(guild_id), publish_mode, receive_mode,
            json.dumps(publish_categories)
            if publish_categories is not None else None,
            json.dumps(receive_categories)
            if receive_categories is not None else None,
            trusted_only, str(actor_discord_id))
    return dict(row)


async def get_settings(pool, guild_id: int) -> Dict[str, Any]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM network_server_settings "
            "WHERE guild_id=$1", str(guild_id))
    if not row:
        return {"guild_id": str(guild_id), "publish_mode": "OFF",
                "receive_mode": "OFF", "publish_categories": [],
                "receive_categories": [], "trusted_only": False}
    result = dict(row)
    for key in ("publish_categories", "receive_categories"):
        if isinstance(result.get(key), str):
            result[key] = json.loads(result[key])
    return result


# --- Consent --------------------------------------------------------

async def set_consent(pool, *, source_table: str, listing_id: int,
                      guild_id: int, seller_discord_id: int,
                      consent: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO network_listing_consent (source_table,
                listing_id, guild_id, seller_discord_id, consent)
            VALUES ($1,$2,$3,$4,$5)
            ON CONFLICT (source_table, listing_id) DO UPDATE SET
                consent = EXCLUDED.consent, updated_at = NOW()
            WHERE network_listing_consent.seller_discord_id = $4
              AND network_listing_consent.guild_id = $3
            """,
            source_table, listing_id, str(guild_id),
            str(seller_discord_id), consent)


async def get_consent(conn, source_table, listing_id) -> bool:
    value = await conn.fetchval(
        "SELECT consent FROM network_listing_consent "
        "WHERE source_table=$1 AND listing_id=$2",
        source_table, listing_id)
    return bool(value)


# --- Snapshot + syndication -----------------------------------------

async def _load_source(conn, source_table, listing_id):
    if source_table == "VEHICLE":
        row = await conn.fetchrow(
            "SELECT * FROM vehicle_listings WHERE id=$1", listing_id)
        if not row:
            return None
        listing = dict(row)
        return {
            "guild_id": listing["guild_id"],
            "seller_discord_id": listing["seller_discord_id"],
            "category": "CAR",
            "title": listing["car_name"],
            "asking_price": listing["asking_price"],
            "status": listing["status"],
            "details": {
                "state_price": listing.get("state_price"),
                "previous_owners": listing.get("number_of_owners"),
            },
        }
    row = await conn.fetchrow(
        "SELECT * FROM marketplace_listings WHERE id=$1", listing_id)
    if not row:
        return None
    listing = dict(row)
    return {
        "guild_id": listing["guild_id"],
        "seller_discord_id": listing["seller_discord_id"],
        "category": listing["category"],
        "title": listing["title"],
        "asking_price": listing["asking_price"],
        "status": listing["status"],
        "details": _clean_details(listing.get("details")),
    }


async def _queue_job(conn, *, action, source_guild_id,
                     destination_guild_id, snapshot_id,
                     publication_id, version, key):
    await conn.execute(
        """
        INSERT INTO network_syndication_jobs (action,
            source_guild_id, destination_guild_id, snapshot_id,
            publication_id, snapshot_version, idempotency_key)
        VALUES ($1,$2,$3,$4,$5,$6,$7)
        ON CONFLICT (idempotency_key) DO NOTHING
        """,
        action, str(source_guild_id), str(destination_guild_id),
        snapshot_id, publication_id, version, key)


async def syndicate_listing(pool, *, source_table: str,
                            listing_id: int,
                            manual_authorised: bool = False
                            ) -> Dict[str, Any]:
    """Create snapshot + destination publications + queued jobs.
    Returns summary; never syndicates pending/unapproved/opted-out.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            source = await _load_source(conn, source_table, listing_id)
            if source is None:
                raise ValueError("Listing not found.")
            if source["status"] not in ("APPROVED", "ACTIVE"):
                return {"syndicated": 0,
                        "reason": "not_approved"}
            origin = source["guild_id"]
            member = await conn.fetchval(
                "SELECT status FROM network_servers "
                "WHERE guild_id=$1", origin)
            if member != "ACTIVE":
                return {"syndicated": 0, "reason": "not_member"}
            if not await get_consent(conn, source_table, listing_id):
                return {"syndicated": 0, "reason": "no_consent"}
            settings_row = await conn.fetchrow(
                "SELECT * FROM network_server_settings "
                "WHERE guild_id=$1", origin)
            settings = dict(settings_row) if settings_row else {}
            publish_mode = settings.get("publish_mode", "OFF")
            if publish_mode == "OFF":
                return {"syndicated": 0, "reason": "publish_off"}
            if publish_mode == "MANUAL" and not manual_authorised:
                return {"syndicated": 0, "reason": "manual_required"}
            pub_cats = settings.get("publish_categories") or []
            if isinstance(pub_cats, str):
                pub_cats = json.loads(pub_cats)
            if pub_cats and source["category"] not in pub_cats:
                return {"syndicated": 0, "reason": "category_off"}

            guild_name = await conn.fetchval(
                "SELECT guild_name FROM connected_servers "
                "WHERE guild_id=$1", origin)
            snapshot = await conn.fetchrow(
                """
                INSERT INTO network_listing_snapshots (public_id,
                    source_table, listing_id, origin_guild_id,
                    origin_guild_name, category, title,
                    asking_price, public_details,
                    seller_discord_id, status, consent)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10,
                        'APPROVED',TRUE)
                ON CONFLICT (source_table, listing_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    asking_price = EXCLUDED.asking_price,
                    public_details = EXCLUDED.public_details,
                    status = 'APPROVED', consent = TRUE,
                    version = network_listing_snapshots.version + 1,
                    updated_at = NOW()
                RETURNING *
                """,
                public_id(source_table, listing_id), source_table,
                listing_id, origin, guild_name, source["category"],
                source["title"][:200], source["asking_price"],
                json.dumps(_clean_details(source["details"])),
                source["seller_discord_id"])
            snapshot = dict(snapshot)

            destinations = await conn.fetch(
                """
                SELECT s.guild_id, st.receive_mode,
                       st.receive_categories, st.trusted_only
                FROM network_servers s
                JOIN network_server_settings st
                    ON st.guild_id = s.guild_id
                WHERE s.status = 'ACTIVE' AND s.guild_id <> $1
                  AND st.receive_mode IN ('AUTO','REVIEW')
                """, origin)
            created = 0
            for dest in destinations:
                dest_id = dest["guild_id"]
                recv_cats = dest["receive_categories"] or []
                if isinstance(recv_cats, str):
                    recv_cats = json.loads(recv_cats)
                if recv_cats and source["category"] not in recv_cats:
                    continue
                blocked = await conn.fetchval(
                    "SELECT 1 FROM network_blocklists "
                    "WHERE guild_id=$1 AND blocked_guild_id=$2 "
                    "AND (category IS NULL OR category=$3)",
                    dest_id, origin, source["category"])
                if blocked:
                    continue
                connection = await conn.fetchval(
                    "SELECT status FROM network_connections "
                    "WHERE source_guild_id=$1 "
                    "AND destination_guild_id=$2", origin, dest_id)
                if connection in ("BLOCKED", "SUSPENDED"):
                    continue
                if dest["trusted_only"] and connection != "ACTIVE":
                    continue
                pub_status = ("PENDING_REVIEW"
                              if dest["receive_mode"] == "REVIEW"
                              else "PENDING")
                pub = await conn.fetchrow(
                    """
                    INSERT INTO network_listing_publications (
                        snapshot_id, destination_guild_id, status,
                        snapshot_version)
                    VALUES ($1,$2,$3,$4)
                    ON CONFLICT (snapshot_id, destination_guild_id)
                    DO UPDATE SET
                        snapshot_version = EXCLUDED.snapshot_version,
                        updated_at = NOW()
                    RETURNING *
                    """,
                    snapshot["id"], dest_id, pub_status,
                    snapshot["version"])
                if pub_status == "PENDING":
                    await _queue_job(
                        conn, action="CREATE_PUBLICATION",
                        source_guild_id=int(origin),
                        destination_guild_id=int(dest_id),
                        snapshot_id=snapshot["id"],
                        publication_id=pub["id"],
                        version=snapshot["version"],
                        key=(f"create:{snapshot['id']}:{dest_id}:"
                             f"{snapshot['version']}"))
                created += 1
            await _audit(conn, origin, None, "NETWORK_SYNDICATED",
                         {"public_id": snapshot["public_id"],
                          "destinations": created})
    return {"syndicated": created, "public_id": snapshot["public_id"],
            "snapshot_id": snapshot["id"],
            "version": snapshot["version"]}


async def sync_listing(pool, *, source_table: str,
                       listing_id: int) -> Dict[str, Any]:
    """Propagate edit/sold/removed/expired/rejected to mirrors."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            source = await _load_source(conn, source_table, listing_id)
            snap = await conn.fetchrow(
                "SELECT * FROM network_listing_snapshots "
                "WHERE source_table=$1 AND listing_id=$2",
                source_table, listing_id)
            if snap is None:
                return {"updated": 0, "reason": "no_snapshot"}
            snap = dict(snap)
            if source is None:
                new_status, action = "REMOVED", "REMOVE_PUBLICATION"
            elif source["status"] in ("SOLD",):
                new_status, action = "SOLD", "MARK_SOLD"
            elif source["status"] in ("EXPIRED",):
                new_status, action = "EXPIRED", "EXPIRE_PUBLICATION"
            elif source["status"] in ("REMOVED", "REJECTED"):
                new_status, action = "REMOVED", "REMOVE_PUBLICATION"
            elif source["status"] in ("APPROVED", "ACTIVE"):
                new_status, action = "APPROVED", "UPDATE_PUBLICATION"
            else:
                new_status, action = "PENDING", "REMOVE_PUBLICATION"
            updated = await conn.fetchrow(
                """
                UPDATE network_listing_snapshots SET
                    status=$2, title=COALESCE($3,title),
                    asking_price=COALESCE($4,asking_price),
                    version=version+1, updated_at=NOW()
                WHERE id=$1 RETURNING *
                """,
                snap["id"], new_status,
                source["title"][:200] if source else None,
                source["asking_price"] if source else None)
            version = updated["version"]
            pubs = await conn.fetch(
                "SELECT * FROM network_listing_publications "
                "WHERE snapshot_id=$1 AND status NOT IN "
                "('HIDDEN','REMOVED')", snap["id"])
            for pub in pubs:
                await _queue_job(
                    conn, action=action,
                    source_guild_id=int(snap["origin_guild_id"]),
                    destination_guild_id=int(
                        pub["destination_guild_id"]),
                    snapshot_id=snap["id"], publication_id=pub["id"],
                    version=version,
                    key=f"{action.lower()}:{pub['id']}:{version}")
            return {"updated": len(pubs), "status": new_status,
                    "version": version}


async def withdraw_consent(pool, *, source_table: str,
                           listing_id: int, guild_id: int,
                           seller_discord_id: int) -> None:
    await set_consent(pool, source_table=source_table,
                      listing_id=listing_id, guild_id=guild_id,
                      seller_discord_id=seller_discord_id,
                      consent=False)
    async with pool.acquire() as conn:
        async with conn.transaction():
            snap = await conn.fetchrow(
                "SELECT * FROM network_listing_snapshots "
                "WHERE source_table=$1 AND listing_id=$2",
                source_table, listing_id)
            if not snap:
                return
            await conn.execute(
                "UPDATE network_listing_snapshots SET "
                "consent=FALSE, status='REMOVED', "
                "version=version+1, updated_at=NOW() WHERE id=$1",
                snap["id"])
            pubs = await conn.fetch(
                "SELECT * FROM network_listing_publications "
                "WHERE snapshot_id=$1 AND status IN "
                "('PUBLISHED','PENDING','PENDING_REVIEW')",
                snap["id"])
            for pub in pubs:
                await _queue_job(
                    conn, action="REMOVE_PUBLICATION",
                    source_guild_id=guild_id,
                    destination_guild_id=int(
                        pub["destination_guild_id"]),
                    snapshot_id=snap["id"], publication_id=pub["id"],
                    version=snap["version"] + 1,
                    key=f"withdraw:{pub['id']}:{snap['version']+1}")


# --- Jobs -----------------------------------------------------------

async def claim_jobs(pool, limit: int = 20) -> List[Dict[str, Any]]:
    """Claim due jobs incl. expired processing leases (restart
    recovery). One destination's failure never blocks others."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            UPDATE network_syndication_jobs SET
                status='PROCESSING', locked_at=NOW(),
                attempts=attempts+1
            WHERE id IN (
                SELECT id FROM network_syndication_jobs
                WHERE (status='PENDING' AND next_retry_at <= NOW())
                   OR (status='PROCESSING'
                       AND locked_at < NOW() - INTERVAL '5 minutes')
                ORDER BY created_at LIMIT $1
                FOR UPDATE SKIP LOCKED)
            RETURNING *
            """, limit)
    return [dict(r) for r in rows]


async def complete_job(pool, job_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE network_syndication_jobs SET status='DONE', "
            "completed_at=NOW(), locked_at=NULL WHERE id=$1",
            job_id)


async def fail_job(pool, job_id: int, error: str) -> str:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE network_syndication_jobs SET
                status = CASE WHEN attempts >= max_attempts
                              THEN 'FAILED' ELSE 'PENDING' END,
                next_retry_at = NOW() + (
                    INTERVAL '1 minute' * POWER(2, attempts)),
                locked_at = NULL, last_error = $2
            WHERE id=$1 RETURNING status
            """, job_id, str(error)[:500])
    return row["status"] if row else "FAILED"


async def record_publication_message(pool, *, publication_id: int,
                                     channel_id: int,
                                     message_id: int,
                                     status: str = "PUBLISHED"):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE network_listing_publications SET "
            "channel_id=$2, message_id=$3, status=$4, "
            "updated_at=NOW() WHERE id=$1",
            publication_id, str(channel_id), str(message_id), status)


async def set_publication_status(pool, publication_id: int,
                                 status: str):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE network_listing_publications SET status=$2, "
            "updated_at=NOW() WHERE id=$1", publication_id, status)


async def get_publication_context(pool, publication_id: int):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT p.*, s.public_id, s.title, s.asking_price,
                   s.category, s.origin_guild_id,
                   s.origin_guild_name, s.seller_discord_id,
                   s.status AS snapshot_status, s.public_details,
                   s.version
            FROM network_listing_publications p
            JOIN network_listing_snapshots s
                ON s.id = p.snapshot_id
            WHERE p.id=$1
            """, publication_id)
    return dict(row) if row else None


# --- Moderation / inquiries / search --------------------------------

async def hide_local(pool, *, publication_id: int, guild_id: int,
                     actor_discord_id: int) -> None:
    """Local hide only; source listing untouched."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            result = await conn.execute(
                "UPDATE network_listing_publications SET "
                "status='HIDDEN', updated_at=NOW() "
                "WHERE id=$1 AND destination_guild_id=$2",
                publication_id, str(guild_id))
            if result.endswith("0"):
                raise ValueError("Publication not in this guild.")
            await _audit(conn, guild_id, actor_discord_id,
                         "NETWORK_LOCAL_HIDE",
                         {"publication_id": publication_id})


async def report_listing(pool, *, public_id_value: str,
                         reporter_discord_id: int,
                         reporter_guild_id: int,
                         reason: str) -> Dict[str, Any]:
    async with pool.acquire() as conn:
        snap = await conn.fetchrow(
            "SELECT id FROM network_listing_snapshots "
            "WHERE public_id=$1", public_id_value)
        if not snap:
            raise ValueError("Listing not found.")
        row = await conn.fetchrow(
            "INSERT INTO network_reports (snapshot_id, "
            "reporter_discord_id, reporter_guild_id, reason) "
            "VALUES ($1,$2,$3,$4) RETURNING *",
            snap["id"], str(reporter_discord_id),
            str(reporter_guild_id), reason[:1000])
    return dict(row)


async def block_source(pool, *, guild_id: int,
                       blocked_guild_id: int,
                       category: Optional[str] = None,
                       actor_discord_id: int) -> None:
    if category and category not in CATEGORIES:
        raise ValueError("Invalid category.")
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO network_blocklists (guild_id, "
            "blocked_guild_id, category, created_by_discord_id) "
            "VALUES ($1,$2,$3,$4) ON CONFLICT DO NOTHING",
            str(guild_id), str(blocked_guild_id), category,
            str(actor_discord_id))


async def create_inquiry(pool, *, public_id_value: str,
                         buyer_discord_id: int,
                         buyer_guild_id: int,
                         message: Optional[str] = None
                         ) -> Dict[str, Any]:
    async with pool.acquire() as conn:
        async with conn.transaction():
            snap = await conn.fetchrow(
                "SELECT * FROM network_listing_snapshots "
                "WHERE public_id=$1 FOR UPDATE", public_id_value)
            if not snap:
                raise ValueError("Listing not found.")
            if snap["status"] != "APPROVED" or not snap["consent"]:
                raise ValueError(
                    "This listing is no longer available.")
            if str(buyer_discord_id) == snap["seller_discord_id"]:
                raise ValueError("You cannot inquire on your own "
                                 "listing.")
            row = await conn.fetchrow(
                """
                INSERT INTO network_inquiries (snapshot_id,
                    buyer_discord_id, buyer_guild_id,
                    seller_discord_id, origin_guild_id, message)
                VALUES ($1,$2,$3,$4,$5,$6) RETURNING *
                """,
                snap["id"], str(buyer_discord_id),
                str(buyer_guild_id), snap["seller_discord_id"],
                snap["origin_guild_id"],
                (message or "")[:1000] or None)
            await _queue_job(
                conn, action="SEND_INQUIRY_NOTIFICATION",
                source_guild_id=int(snap["origin_guild_id"]),
                destination_guild_id=int(snap["origin_guild_id"]),
                snapshot_id=snap["id"], publication_id=None,
                version=snap["version"],
                key=f"inquiry:{row['id']}")
    result = dict(row)
    result["public_id"] = public_id_value
    return result


async def close_inquiry(pool, *, inquiry_id: int,
                        actor_discord_id: int) -> None:
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE network_inquiries SET status='CLOSED', "
            "updated_at=NOW() WHERE id=$1 AND "
            "(seller_discord_id=$2 OR buyer_discord_id=$2)",
            inquiry_id, str(actor_discord_id))
        if result.endswith("0"):
            raise ValueError("Inquiry not found or not yours.")


async def list_inquiries(pool, *, discord_id: int) -> List[Dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT i.*, s.public_id, s.title
            FROM network_inquiries i
            JOIN network_listing_snapshots s
                ON s.id = i.snapshot_id
            WHERE i.seller_discord_id=$1
               OR i.buyer_discord_id=$1
            ORDER BY i.created_at DESC LIMIT 25
            """, str(discord_id))
    return [dict(r) for r in rows]


async def search(pool, *, category: Optional[str] = None,
                 query: Optional[str] = None,
                 min_price: Optional[int] = None,
                 max_price: Optional[int] = None,
                 origin_guild_id: Optional[int] = None,
                 limit: int = 25) -> List[Dict[str, Any]]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT s.public_id, s.title, s.asking_price,
                   s.category, s.origin_guild_id,
                   s.origin_guild_name, s.status, s.created_at
            FROM network_listing_snapshots s
            JOIN network_servers ns
                ON ns.guild_id = s.origin_guild_id
               AND ns.status = 'ACTIVE'
            WHERE s.status = 'APPROVED' AND s.consent = TRUE
              AND ($1::text IS NULL OR s.category = $1)
              AND ($2::text IS NULL
                   OR s.title ILIKE '%' || $2 || '%')
              AND ($3::bigint IS NULL OR s.asking_price >= $3)
              AND ($4::bigint IS NULL OR s.asking_price <= $4)
              AND ($5::text IS NULL OR s.origin_guild_id = $5)
            ORDER BY s.created_at DESC LIMIT $6
            """,
            category, query, min_price, max_price,
            str(origin_guild_id) if origin_guild_id else None,
            limit)
    return [dict(r) for r in rows]


async def publication_summary(pool, *, source_table: str,
                              listing_id: int) -> Dict[str, Any]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT p.status, COUNT(*) AS n
            FROM network_listing_publications p
            JOIN network_listing_snapshots s
                ON s.id = p.snapshot_id
            WHERE s.source_table=$1 AND s.listing_id=$2
            GROUP BY p.status
            """, source_table, listing_id)
    summary = {r["status"]: r["n"] for r in rows}
    summary["shared_with"] = sum(summary.values())
    return summary


async def analytics(pool) -> Dict[str, Any]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT
              (SELECT COUNT(*) FROM network_servers
               WHERE status='ACTIVE') AS active_servers,
              (SELECT COUNT(*) FROM network_listing_snapshots)
                  AS original_listings,
              (SELECT COUNT(*) FROM network_listing_publications)
                  AS publications,
              (SELECT COUNT(*) FROM network_syndication_jobs
               WHERE status='FAILED') AS failed_jobs,
              (SELECT COUNT(*) FROM network_syndication_jobs
               WHERE status='DONE') AS done_jobs,
              (SELECT COUNT(*) FROM network_inquiries)
                  AS inquiries
            """)
    return dict(row)


async def scan_approved(pool, limit: int = 50) -> int:
    """Worker scan: syndicate newly approved consented listings and
    sync status changes. Restart-safe and idempotent."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT 'VEHICLE' AS source_table, v.id
            FROM vehicle_listings v
            JOIN network_listing_consent c
                ON c.source_table='VEHICLE' AND c.listing_id=v.id
               AND c.consent=TRUE
            WHERE v.status='ACTIVE'
            UNION ALL
            SELECT 'MARKETPLACE', m.id
            FROM marketplace_listings m
            JOIN network_listing_consent c
                ON c.source_table='MARKETPLACE'
               AND c.listing_id=m.id AND c.consent=TRUE
            WHERE m.status='APPROVED'
            LIMIT $1
            """, limit)
    count = 0
    for row in rows:
        result = await syndicate_listing(
            pool, source_table=row["source_table"],
            listing_id=row["id"])
        count += result.get("syndicated", 0)
    return count
