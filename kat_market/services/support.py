"""Errors & Fixes support workflow (Milestone H).

Permanent Report ID, private staff handling, DM updates, member
replies with screenshots, closure only after member confirmation
or documented staff closure.
"""

import logging
from typing import Any, Dict, List

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.support")
STATUSES = ["SUBMITTED", "UNDER_REVIEW", "FIX_IN_PROGRESS",
            "AWAITING_MEMBER", "RESOLVED", "CLOSED"]


async def submit_report(pool, *, guild_id, reporter_discord_id,
                        title, description):
    if not title or len(title.strip()) < 3:
        raise ValueError("Give the issue a short title.")
    if not description or len(description.strip()) < 10:
        raise ValueError("Describe the issue (at least 10 characters).")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                INSERT INTO support_reports (
                    guild_id, reporter_discord_id, title, description
                ) VALUES ($1,$2,$3,$4) RETURNING *
                """,
                str(guild_id), str(reporter_discord_id),
                title.strip()[:160], description.strip())
            await connection.execute(
                """
                INSERT INTO support_messages (
                    report_id, author_discord_id, is_staff, content
                ) VALUES ($1,$2,FALSE,$3)
                """, row["id"], str(reporter_discord_id),
                description.strip())
    return dict(row)


async def get_report(pool, *, guild_id, report_id):
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT * FROM support_reports WHERE id=$1 AND guild_id=$2",
            report_id, str(guild_id))
    return dict(row) if row else None


async def add_message(pool, *, guild_id, report_id, author_discord_id,
                      content, is_staff=False, attachment_key=None):
    report = await get_report(
        pool, guild_id=guild_id, report_id=report_id)
    if report is None:
        raise ValueError("Support report not found in this server.")
    if report["status"] == "CLOSED":
        raise ValueError("This report is closed.")
    if not is_staff and str(author_discord_id) != report[
            "reporter_discord_id"]:
        raise ValueError("Only the reporter or staff can reply.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                INSERT INTO support_messages (
                    report_id, author_discord_id, is_staff, content,
                    attachment_key
                ) VALUES ($1,$2,$3,$4,$5) RETURNING *
                """,
                report_id, str(author_discord_id), is_staff,
                content, attachment_key)
            new_status = "AWAITING_MEMBER" if is_staff else "UNDER_REVIEW"
            await connection.execute(
                "UPDATE support_reports SET status=$2, "
                "assigned_staff_id=CASE WHEN $3 THEN $4 "
                "ELSE assigned_staff_id END, updated_at=NOW() "
                "WHERE id=$1",
                report_id, new_status, is_staff,
                str(author_discord_id))
    return dict(row)


async def staff_update(pool, *, guild_id, report_id, staff_discord_id,
                       status, resolution=None):
    if status not in STATUSES:
        raise ValueError("Unknown support status.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE support_reports SET status=$3,
                    assigned_staff_id=$4,
                    resolution=COALESCE($5, resolution),
                    updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 AND status <> 'CLOSED'
                RETURNING *
                """,
                report_id, str(guild_id), status,
                str(staff_discord_id), resolution)
            if row is None:
                raise ValueError("Report not found or already closed.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key=f"SUPPORT_{status}",
                target_type="SUPPORT_REPORT", target_id=report_id,
                reason=resolution or "", details={})
    return dict(row)


async def member_confirm(pool, *, guild_id, report_id,
                         reporter_discord_id, worked):
    """Member confirms fix -> CLOSED; not worked -> back to review."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            report = await connection.fetchrow(
                "SELECT * FROM support_reports WHERE id=$1 "
                "AND guild_id=$2 FOR UPDATE",
                report_id, str(guild_id))
            if report is None:
                raise ValueError("Support report not found.")
            if str(reporter_discord_id) != report[
                    "reporter_discord_id"]:
                raise ValueError("Only the reporter can confirm.")
            if report["status"] not in ("RESOLVED", "AWAITING_MEMBER"):
                raise ValueError(
                    "Staff have not marked this resolved yet.")
            row = await connection.fetchrow(
                """
                UPDATE support_reports SET
                    status=$2, member_confirmed=$3,
                    closed_at=CASE WHEN $3 THEN NOW()
                                   ELSE closed_at END,
                    updated_at=NOW()
                WHERE id=$1 RETURNING *
                """,
                report_id, "CLOSED" if worked else "UNDER_REVIEW",
                worked)
    return dict(row)


async def staff_close(pool, *, guild_id, report_id, staff_discord_id,
                      reason):
    """Documented staff closure (audited, reason required)."""
    if not reason or len(reason.strip()) < 5:
        raise ValueError("A closure reason is required.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE support_reports SET status='CLOSED',
                    resolution=$3, closed_at=NOW(), updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 AND status <> 'CLOSED'
                RETURNING *
                """, report_id, str(guild_id), reason.strip())
            if row is None:
                raise ValueError("Report not found or already closed.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key="SUPPORT_STAFF_CLOSED",
                target_type="SUPPORT_REPORT", target_id=report_id,
                reason=reason.strip(), details={})
    return dict(row)


async def report_messages(pool, *, guild_id, report_id):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT message.* FROM support_messages AS message
            JOIN support_reports AS report
              ON report.id=message.report_id
            WHERE message.report_id=$1 AND report.guild_id=$2
            ORDER BY message.id
            """, report_id, str(guild_id))
    return [dict(r) for r in rows]


async def my_reports(pool, *, guild_id, reporter_discord_id):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT * FROM support_reports WHERE guild_id=$1 "
            "AND reporter_discord_id=$2 ORDER BY id DESC LIMIT 20",
            str(guild_id), str(reporter_discord_id))
    return [dict(r) for r in rows]
