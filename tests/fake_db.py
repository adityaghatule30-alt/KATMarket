"""In-memory fake of the asyncpg pool for approval-system tests.

It implements only the queries the approval code issues, with the same
conditional-update semantics as PostgreSQL: a listing can be claimed
only while it is still PENDING, and a second final review record for
the same listing is rejected.

It also enforces the legacy Neon production constraints:
staff_role_configs requires role_key + display_name,
staff_role_permissions requires role_key + granted_by_discord_id and
a (guild_id, role_key) foreign key to staff_role_configs,
vehicle_listing_reviews requires staff_discord_id, and
staff_permission_overrides uses effect ('ALLOW'/'DENY') with
changed_by_discord_id. Live Neon behaviour is not proven here.
"""

import asyncio
import json
from contextlib import asynccontextmanager


def _norm(sql):
    return " ".join(sql.split())


class FakeConnection:
    def __init__(self, pool):
        self.pool = pool

    @asynccontextmanager
    async def transaction(self):
        # Serialise transactions like row locks would for the
        # conditional UPDATE ... WHERE status = 'PENDING' claim.
        async with self.pool.lock:
            yield

    async def fetchrow(self, sql, *params):
        query = _norm(sql)
        pool = self.pool

        if "FROM staff_permission_overrides" in query:
            guild_id, user_id, key = params
            row = pool.overrides.get((guild_id, user_id, key))
            return None if row is None else dict(row)

        if query.startswith("UPDATE vehicle_listings SET status"):
            if pool.fail_on_decide:
                raise RuntimeError("simulated Neon connection failure")
            listing_id, guild_id, decision, reviewer, reason = params
            listing = pool.listings.get(listing_id)
            if (
                listing is None
                or str(listing["guild_id"]) != guild_id
                or listing["status"] != "PENDING"
            ):
                return None
            listing["status"] = decision
            listing["reviewed_by_discord_id"] = reviewer
            listing["reviewed_at"] = "2026-12-20T00:00:00Z"
            listing["rejection_reason"] = reason
            return dict(listing)

        if "INSERT INTO discord_action_queue" in query:
            guild_id, listing_id, action_type, dedupe_key, payload, manual_retry = params
            existing = pool.action_queue.get(dedupe_key)
            if existing is None:
                pool.action_seq += 1
                existing = {
                    "id": pool.action_seq,
                    "guild_id": guild_id,
                    "listing_id": listing_id,
                    "action_type": action_type,
                    "dedupe_key": dedupe_key,
                    "payload": json.loads(payload),
                    "status": "PENDING",
                    "attempts": 0,
                    "total_attempts": 0,
                    "last_error": None,
                    "delivered_at": None,
                    "delivery_message_id": None,
                }
                pool.action_queue[dedupe_key] = existing
            else:
                existing["payload"] = json.loads(payload)
                if existing["status"] != "DONE":
                    if manual_retry and existing["status"] == "FAILED":
                        existing["attempts"] = 0
                    existing["status"] = "PENDING"
            return dict(existing)

        if "FROM vehicle_listings" in query and "WHERE id" in query:
            listing_id, guild_id = params
            listing = pool.listings.get(listing_id)
            if listing is None or str(listing["guild_id"]) != guild_id:
                return None
            return dict(listing)

        raise AssertionError(f"Unexpected fetchrow SQL: {query}")

    async def fetchval(self, sql, *params):
        query = _norm(sql)
        pool = self.pool

        if "pg_advisory_xact_lock" in query:
            return 1

        if query.startswith("INSERT INTO vehicle_listings"):
            (guild_id, seller_id, car_name, state_price, asking_price,
             owners, submission_channel, review_channel,
             public_channel, catalogue_id) = params
            if state_price <= 0 or asking_price <= 0:
                raise RuntimeError("positive price check violation")
            if owners < 1:
                raise RuntimeError("number_of_owners check violation")
            new_id = max(pool.listings, default=0) + 1
            pool.listings[new_id] = {
                "id": new_id, "guild_id": guild_id,
                "seller_discord_id": seller_id, "car_name": car_name,
                "state_price": state_price,
                "asking_price": asking_price,
                "number_of_owners": owners, "status": "PENDING",
                "review_channel_id": review_channel,
                "review_message_id": None,
                "public_channel_id": public_channel,
                "public_message_id": None,
                "recent_submission": True,
                "catalogue_id": catalogue_id,
            }
            return new_id

        if "FROM staff_role_configs" in query:
            guild_id, role_ids, key = params
            for (cfg_guild, role_key), config in pool.role_configs.items():
                if cfg_guild != guild_id or not config["is_active"]:
                    continue
                if config["discord_role_id"] not in role_ids:
                    continue
                permission = pool.role_permissions.get(
                    (guild_id, role_key, key)
                )
                if permission is not None and permission["is_active"]:
                    return True
            return False

        if "COUNT(*) FROM vehicle_listings" in query and "status = 'PENDING'" in query:
            guild_id, seller_id = params
            return sum(
                1 for row in pool.listings.values()
                if str(row["guild_id"]) == guild_id
                and str(row["seller_discord_id"]) == seller_id
                and row["status"] == "PENDING"
            )

        if "created_at > NOW()" in query:
            guild_id, seller_id, _seconds = params
            return sum(
                1 for row in pool.listings.values()
                if str(row["guild_id"]) == guild_id
                and str(row["seller_discord_id"]) == seller_id
                and row.get("recent_submission")
            )

        if "LOWER(car_name)" in query:
            guild_id, seller_id, car_name, asking_price = params
            for row in pool.listings.values():
                if (
                    str(row["guild_id"]) == guild_id
                    and str(row["seller_discord_id"]) == seller_id
                    and row["car_name"].lower() == car_name.lower()
                    and row["asking_price"] == asking_price
                    and row["status"] in ("PENDING", "APPROVED")
                ):
                    return row["id"]
            return None

        if "FROM server_channel_bindings" in query:
            guild_id, channel_key = params
            return pool.bindings.get((guild_id, channel_key))

        raise AssertionError(f"Unexpected fetchval SQL: {query}")

    async def fetch(self, sql, *params):
        query = _norm(sql)
        pool = self.pool

        if "FROM vehicle_listing_images" in query:
            listing_id, guild_id = params
            listing = pool.listings.get(listing_id)
            if listing is None or str(listing["guild_id"]) != guild_id:
                return []
            return [
                dict(row)
                for row in pool.images
                if row["listing_id"] == listing_id
            ]

        if "UPDATE discord_action_queue" in query and "PROCESSING" in query:
            _limit, max_attempts, listing_id, guild_id = params
            claimed = []
            for row in pool.action_queue.values():
                if row["status"] not in ("PENDING", "FAILED"):
                    continue
                if row["attempts"] >= max_attempts:
                    continue
                if listing_id is not None and row["listing_id"] != listing_id:
                    continue
                if guild_id is not None and str(row["guild_id"]) != guild_id:
                    continue
                row["status"] = "PROCESSING"
                row["attempts"] += 1
                row["total_attempts"] = row.get("total_attempts", 0) + 1
                claimed.append(dict(row))
            return claimed

        if "FROM discord_action_queue" in query:
            listing_id, guild_id = params
            return [
                dict(row)
                for row in pool.action_queue.values()
                if row["listing_id"] == listing_id
                and str(row["guild_id"]) == guild_id
            ]

        if "FROM vehicle_listings" in query and "status = 'PENDING'" in query:
            return [
                {
                    "id": listing["id"],
                    "guild_id": listing["guild_id"],
                    "review_channel_id": listing.get("review_channel_id"),
                    "review_message_id": listing.get("review_message_id"),
                }
                for listing in pool.listings.values()
                if listing["status"] == "PENDING"
                and listing.get("review_message_id")
            ]

        raise AssertionError(f"Unexpected fetch SQL: {query}")

    async def executemany(self, sql, args):
        query = _norm(sql)
        if "INSERT INTO vehicle_listing_images" in query:
            for (listing_id, image_type, bucket, key, filename,
                 content_type, size, uploader) in args:
                self.pool.images.append({
                    "listing_id": listing_id, "image_type": image_type,
                    "bucket_name": bucket, "object_key": key,
                    "original_filename": filename,
                    "content_type": content_type,
                    "file_size_bytes": size,
                })
            return
        raise AssertionError(f"Unexpected executemany SQL: {query}")

    async def execute(self, sql, *params):
        query = _norm(sql)
        pool = self.pool

        if query.startswith("INSERT INTO staff_role_configs"):
            (
                guild_id,
                role_key,
                discord_role_id,
                display_name,
                hierarchy_level,
                actor,
            ) = params
            # Legacy NOT NULL columns.
            if not role_key or not discord_role_id or not display_name:
                raise RuntimeError(
                    "staff_role_configs legacy NOT NULL violation"
                )
            existing = pool.role_configs.get((guild_id, role_key))
            pool.role_configs[(guild_id, role_key)] = {
                "guild_id": guild_id,
                "role_key": role_key,
                "discord_role_id": discord_role_id,
                "display_name": display_name,
                # ON CONFLICT preserves the existing hierarchy level.
                "hierarchy_level": (
                    existing["hierarchy_level"]
                    if existing is not None
                    else hierarchy_level
                ),
                "is_active": True,
                "configured_by_discord_id": actor,
                # Legacy created_by is preserved on re-setup.
                "created_by_discord_id": (
                    existing.get("created_by_discord_id")
                    if existing is not None
                    and existing.get("created_by_discord_id")
                    else actor
                ),
            }
            return "INSERT 0 1"

        if query.startswith("INSERT INTO staff_role_permissions"):
            guild_id, role_key, key, actor, discord_role_id = params
            if not role_key:
                raise RuntimeError(
                    "staff_role_permissions.role_key NOT NULL violation"
                )
            # Legacy foreign key (guild_id, role_key).
            if (guild_id, role_key) not in pool.role_configs:
                raise RuntimeError(
                    "staff_role_permissions foreign key violation: "
                    "no staff_role_configs row for (guild_id, role_key)"
                )
            pool.role_permissions[(guild_id, role_key, key)] = {
                "guild_id": guild_id,
                "role_key": role_key,
                "permission_key": key,
                "granted_by_discord_id": actor,
                "configured_by_discord_id": actor,
                "discord_role_id": discord_role_id,
                "is_active": True,
            }
            return "INSERT 0 1"

        if query.startswith("INSERT INTO staff_audit_logs"):
            (
                guild_id,
                actor_id,
                action_key,
                target_type,
                target_id,
                reason,
                details,
            ) = params
            pool.audit_logs.append(
                {
                    "guild_id": guild_id,
                    "actor_discord_id": actor_id,
                    "action_key": action_key,
                    "target_type": target_type,
                    "target_id": target_id,
                    "reason": reason,
                    "details": json.loads(details),
                }
            )
            return "INSERT 0 1"

        if query.startswith("INSERT INTO vehicle_listing_reviews"):
            # staff_discord_id is bound once and used for both the
            # legacy staff_discord_id and reviewer_discord_id columns.
            listing_id, guild_id, staff_id, decision, reason = params
            if not staff_id:
                raise RuntimeError(
                    "vehicle_listing_reviews.staff_discord_id "
                    "NOT NULL violation"
                )
            if any(
                row["listing_id"] == listing_id
                for row in pool.reviews
            ):
                raise RuntimeError("duplicate final review record")
            pool.reviews.append(
                {
                    "listing_id": listing_id,
                    "guild_id": guild_id,
                    "staff_discord_id": staff_id,
                    "reviewer_discord_id": staff_id,
                    "decision": decision,
                    "reason": reason,
                }
            )
            return "INSERT 0 1"

        if query.startswith("INSERT INTO staff_members"):
            guild_id, user_id = params
            existing = pool.staff_members.get((guild_id, user_id), {})
            pool.staff_members[(guild_id, user_id)] = {
                "guild_id": guild_id,
                "discord_user_id": user_id,
                "is_active": True,
                "status": "ACTIVE",
                "staff_title": existing.get(
                    "staff_title", "Vehicle Reviewer"
                ),
                "appointed_by_discord_id": existing.get(
                    "appointed_by_discord_id"
                ),
                "appointed_at": existing.get(
                    "appointed_at", "2026-12-20T00:00:00Z"
                ),
                "last_review_at": "2026-12-20T00:00:00Z",
            }
            return "INSERT 0 1"

        if query.startswith("UPDATE vehicle_listings SET review_channel_id"):
            (
                listing_id,
                guild_id,
                review_channel_id,
                review_message_id,
                public_channel_id,
                public_message_id,
            ) = params
            listing = pool.listings.get(listing_id)
            if listing is None or str(listing["guild_id"]) != guild_id:
                return "UPDATE 0"
            for field, value in (
                ("review_channel_id", review_channel_id),
                ("review_message_id", review_message_id),
                ("public_channel_id", public_channel_id),
                ("public_message_id", public_message_id),
            ):
                if value is not None:
                    listing[field] = value
            return "UPDATE 1"

        if "UPDATE discord_action_queue" in query and "'DONE'" in query:
            action_id, delivery_message_id = params
            for row in pool.action_queue.values():
                if row["id"] == action_id:
                    row["status"] = "DONE"
                    row["last_error"] = None
                    row["delivered_at"] = "2026-12-20T00:00:00Z"
                    if delivery_message_id is not None:
                        row["delivery_message_id"] = delivery_message_id
            return "UPDATE 1"

        if "UPDATE discord_action_queue" in query and "'FAILED'" in query:
            action_id, error, _backoff = params
            for row in pool.action_queue.values():
                if row["id"] == action_id:
                    row["status"] = "FAILED"
                    row["last_error"] = error
            return "UPDATE 1"

        raise AssertionError(f"Unexpected execute SQL: {query}")


class FakePool:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.listings = {}
        self.images = []
        self.reviews = []
        self.audit_logs = []
        self.role_configs = {}
        self.role_permissions = {}
        self.overrides = {}
        self.staff_members = {}
        self.bindings = {}
        self.action_queue = {}
        self.action_seq = 0
        self.fail_on_decide = False

    @asynccontextmanager
    async def acquire(self):
        yield FakeConnection(self)

    def add_listing(self, **overrides):
        listing = {
            "id": 7,
            "guild_id": "100",
            "seller_discord_id": "200",
            "car_name": "BMW 987",
            "state_price": 5_000_000,
            "asking_price": 6_500_000,
            "number_of_owners": 2,
            "status": "PENDING",
            "reviewed_by_discord_id": None,
            "reviewed_at": None,
            "rejection_reason": None,
            "review_channel_id": "300",
            "review_message_id": "400",
            "public_channel_id": "500",
            "public_message_id": "600",
        }
        listing.update(overrides)
        self.listings[listing["id"]] = listing
        self.images.extend(
            [
                {
                    "listing_id": listing["id"],
                    "image_type": "CAR_SCREENSHOT",
                    "bucket_name": "kat-market-media",
                    "object_key": "vehicles/100/abc/car.png",
                    "original_filename": "car.png",
                    "content_type": "image/png",
                    "file_size_bytes": 10,
                },
                {
                    "listing_id": listing["id"],
                    "image_type": "LICENSE_SCREENSHOT",
                    "bucket_name": "kat-market-media",
                    "object_key": "vehicles/100/abc/licence.png",
                    "original_filename": "licence.png",
                    "content_type": "image/png",
                    "file_size_bytes": 10,
                },
            ]
        )
        return listing

    def configure_staff_role(
        self, guild_id="100", role_id="700", role_key="VEHICLE_REVIEWER"
    ):
        self.role_configs[(guild_id, role_key)] = {
            "guild_id": guild_id,
            "role_key": role_key,
            "discord_role_id": role_id,
            "display_name": "Vehicle Reviewer",
            "hierarchy_level": 50,
            "is_active": True,
            "configured_by_discord_id": "999",
            "created_by_discord_id": "888",
        }
        self.role_permissions[(guild_id, role_key, "VEHICLE_REVIEW")] = {
            "guild_id": guild_id,
            "role_key": role_key,
            "permission_key": "VEHICLE_REVIEW",
            "granted_by_discord_id": "999",
            "configured_by_discord_id": "999",
            "discord_role_id": role_id,
            "is_active": True,
        }

    def set_override(
        self,
        user_id,
        *,
        effect=None,
        is_allowed=None,
        changed_by="999",
        guild_id="100",
        key="VEHICLE_REVIEW",
    ):
        self.overrides[(guild_id, str(user_id), key)] = {
            "effect": effect,
            "is_allowed": is_allowed,
            "changed_by_discord_id": changed_by,
            "configured_by_discord_id": changed_by,
        }
