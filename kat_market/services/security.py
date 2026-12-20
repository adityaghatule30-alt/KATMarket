"""Security Center service (Milestone D).

Core rule: a report NEVER automatically establishes guilt. Only
staff-confirmed cases appear on the public scammer list. Reporter
identity is private and never included in public/search results.
Similar names never link two people automatically.
"""

import logging
from datetime import date
from typing import Any, Dict, List, Optional

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.security")

SCAM_CATEGORIES = [
    "Non-delivery", "Fake listing", "Payment fraud",
    "Account theft", "Impersonation", "Chargeback", "Other",
]
CASE_STATUSES = [
    "REPORTED", "UNDER_INVESTIGATION", "CONFIRMED",
    "REJECTED", "CLEARED",
]
# Allowed staff transitions; CONFIRMED can move to CLEARED via appeal.
TRANSITIONS = {
    "REPORTED": {"UNDER_INVESTIGATION", "REJECTED", "CLEARED"},
    "UNDER_INVESTIGATION": {"CONFIRMED", "REJECTED", "CLEARED"},
    "CONFIRMED": {"CLEARED"},
    "REJECTED": set(),
    "CLEARED": set(),
}
PUBLIC_FIELDS = (
    "id", "accused_discord_id", "accused_username", "ingame_name",
    "ingame_id", "category", "status", "decided_at", "created_at",
)


def _public(row) -> Dict[str, Any]:
    data = dict(row)
    return {k: data.get(k) for k in PUBLIC_FIELDS}


async def submit_report(
    pool, *, guild_id: int, reporter_discord_id: int,
    category: str, description: str,
    accused_discord_id: Optional[int] = None,
    accused_username: Optional[str] = None,
    ingame_name: Optional[str] = None,
    ingame_id: Optional[str] = None,
    incident_date: Optional[date] = None,
    related_listing_id: Optional[int] = None,
    related_transaction_id: Optional[int] = None,
    evidence: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    if category not in SCAM_CATEGORIES:
        raise ValueError(
            "Category must be one of: " + ", ".join(SCAM_CATEGORIES))
    if not description or len(description.strip()) < 10:
        raise ValueError("Describe what happened (at least 10 characters).")
    if not any([accused_discord_id, accused_username,
                ingame_name, ingame_id]):
        raise ValueError(
            "Identify the accused by Discord ID/username or "
            "in-game name/ID.")
    if accused_discord_id and int(accused_discord_id) == int(
            reporter_discord_id):
        raise ValueError("You cannot report yourself.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                INSERT INTO scam_reports (
                    guild_id, reporter_discord_id, accused_discord_id,
                    accused_username, ingame_name, ingame_id, category,
                    description, incident_date, related_listing_id,
                    related_transaction_id
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                RETURNING *
                """,
                str(guild_id), str(reporter_discord_id),
                str(accused_discord_id) if accused_discord_id else None,
                accused_username, ingame_name, ingame_id, category,
                description.strip(), incident_date,
                related_listing_id, related_transaction_id,
            )
            for item in evidence or []:
                await connection.execute(
                    """
                    INSERT INTO scam_report_evidence (
                        report_id, submitted_by_discord_id, bucket_name,
                        object_key, original_filename, content_type,
                        file_size_bytes
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7)
                    """,
                    row["id"], str(reporter_discord_id),
                    item["bucket_name"], item["object_key"],
                    item.get("original_filename"),
                    item.get("content_type"),
                    item.get("file_size_bytes"),
                )
            await connection.execute(
                """
                INSERT INTO scam_case_history (
                    report_id, actor_discord_id, action_key,
                    new_status
                ) VALUES ($1,$2,'REPORT_SUBMITTED','REPORTED')
                """,
                row["id"], str(reporter_discord_id),
            )
    return dict(row)


async def get_report(pool, *, guild_id: int, report_id: int):
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT * FROM scam_reports WHERE id=$1 AND guild_id=$2",
            report_id, str(guild_id))
    return dict(row) if row else None


async def staff_transition(
    pool, *, guild_id: int, report_id: int, staff_discord_id: int,
    new_status: str, reason: str,
) -> Dict[str, Any]:
    """Staff decision with transition guard, history and audit."""
    if new_status not in CASE_STATUSES:
        raise ValueError("Unknown case status.")
    if not reason or len(reason.strip()) < 3:
        raise ValueError("A decision reason is required.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            current = await connection.fetchrow(
                """
                SELECT * FROM scam_reports
                WHERE id=$1 AND guild_id=$2 FOR UPDATE
                """,
                report_id, str(guild_id))
            if current is None:
                raise ValueError("Case not found in this server.")
            previous = current["status"]
            if new_status not in TRANSITIONS.get(previous, set()):
                raise ValueError(
                    f"Cannot move a {previous} case to {new_status}.")
            decided = new_status in ("CONFIRMED", "REJECTED", "CLEARED")
            row = await connection.fetchrow(
                """
                UPDATE scam_reports SET status=$3,
                    assigned_staff_id=COALESCE(assigned_staff_id,$4),
                    decided_by_discord_id=
                        CASE WHEN $5 THEN $4
                             ELSE decided_by_discord_id END,
                    decision_reason=
                        CASE WHEN $5 THEN $6 ELSE decision_reason END,
                    decided_at=
                        CASE WHEN $5 THEN NOW() ELSE decided_at END,
                    updated_at=NOW()
                WHERE id=$1 AND guild_id=$2
                RETURNING *
                """,
                report_id, str(guild_id), new_status,
                str(staff_discord_id), decided, reason.strip(),
            )
            await connection.execute(
                """
                INSERT INTO scam_case_history (
                    report_id, actor_discord_id, action_key,
                    previous_status, new_status, note
                ) VALUES ($1,$2,$3,$4,$5,$6)
                """,
                report_id, str(staff_discord_id),
                f"CASE_{new_status}", previous, new_status,
                reason.strip(),
            )
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key=f"SCAM_CASE_{new_status}",
                target_type="SCAM_REPORT", target_id=report_id,
                reason=reason.strip(),
                details={"previous_status": previous},
            )
    return dict(row)


async def public_scammer_list(pool, *, guild_id: int, limit: int = 20):
    """Only staff-CONFIRMED cases; no reporter identity, ever."""
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT * FROM scam_reports
            WHERE guild_id=$1 AND status='CONFIRMED'
            ORDER BY decided_at DESC NULLS LAST LIMIT $2
            """,
            str(guild_id), limit)
    return [_public(r) for r in rows]


async def research_player(
    pool, *, guild_id: int, query: str, staff: bool = False
) -> List[Dict[str, Any]]:
    """Search by Discord ID/username or in-game name/ID.

    Members only see CONFIRMED cases. Staff see all statuses.
    Reporter identity is stripped for members.
    """
    term = f"%{query.strip()}%"
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT * FROM scam_reports
            WHERE guild_id=$1
              AND ($3 OR status='CONFIRMED')
              AND (accused_discord_id=$2
                   OR accused_username ILIKE $4
                   OR ingame_name ILIKE $4
                   OR ingame_id=$2)
            ORDER BY created_at DESC LIMIT 20
            """,
            str(guild_id), query.strip(), staff, term)
    if staff:
        return [dict(r) for r in rows]
    return [_public(r) for r in rows]


async def my_reports(pool, *, guild_id: int, reporter_discord_id: int):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT id, category, status, created_at, decided_at
            FROM scam_reports
            WHERE guild_id=$1 AND reporter_discord_id=$2
            ORDER BY created_at DESC LIMIT 20
            """,
            str(guild_id), str(reporter_discord_id))
    return [dict(r) for r in rows]


async def case_history(pool, *, guild_id: int, report_id: int):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT history.* FROM scam_case_history AS history
            JOIN scam_reports AS report ON report.id=history.report_id
            WHERE history.report_id=$1 AND report.guild_id=$2
            ORDER BY history.id
            """,
            report_id, str(guild_id))
    return [dict(r) for r in rows]


async def submit_appeal(
    pool, *, guild_id: int, report_id: int,
    appellant_discord_id: int, reason: str,
) -> Dict[str, Any]:
    if not reason or len(reason.strip()) < 10:
        raise ValueError("Explain your appeal (at least 10 characters).")
    report = await get_report(
        pool, guild_id=guild_id, report_id=report_id)
    if report is None:
        raise ValueError("Case not found in this server.")
    if report["status"] != "CONFIRMED":
        raise ValueError("Only confirmed cases can be appealed.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            pending = await connection.fetchval(
                """
                SELECT id FROM scam_appeals
                WHERE report_id=$1 AND status='PENDING' LIMIT 1
                """, report_id)
            if pending is not None:
                raise ValueError("An appeal is already pending.")
            row = await connection.fetchrow(
                """
                INSERT INTO scam_appeals (
                    guild_id, report_id, appellant_discord_id, reason
                ) VALUES ($1,$2,$3,$4) RETURNING *
                """,
                str(guild_id), report_id,
                str(appellant_discord_id), reason.strip())
            await connection.execute(
                """
                INSERT INTO scam_case_history (
                    report_id, actor_discord_id, action_key, note
                ) VALUES ($1,$2,'APPEAL_SUBMITTED',$3)
                """,
                report_id, str(appellant_discord_id), reason.strip())
    return dict(row)


async def decide_appeal(
    pool, *, guild_id: int, appeal_id: int, staff_discord_id: int,
    overturn: bool, reason: str,
) -> Dict[str, Any]:
    """Overturning an appeal clears the case; upholding keeps it."""
    if not reason or len(reason.strip()) < 3:
        raise ValueError("A decision reason is required.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            appeal = await connection.fetchrow(
                """
                SELECT * FROM scam_appeals
                WHERE id=$1 AND guild_id=$2 FOR UPDATE
                """, appeal_id, str(guild_id))
            if appeal is None:
                raise ValueError("Appeal not found in this server.")
            if appeal["status"] != "PENDING":
                raise ValueError("This appeal was already decided.")
            new_status = "OVERTURNED" if overturn else "UPHELD"
            row = await connection.fetchrow(
                """
                UPDATE scam_appeals SET status=$2,
                    decided_by_discord_id=$3, decision_reason=$4,
                    decided_at=NOW()
                WHERE id=$1 RETURNING *
                """,
                appeal_id, new_status, str(staff_discord_id),
                reason.strip())
            if overturn:
                await connection.execute(
                    """
                    UPDATE scam_reports SET status='CLEARED',
                        decided_by_discord_id=$2,
                        decision_reason=$3, decided_at=NOW(),
                        updated_at=NOW()
                    WHERE id=$1 AND status='CONFIRMED'
                    """,
                    appeal["report_id"], str(staff_discord_id),
                    f"Appeal overturned: {reason.strip()}")
            await connection.execute(
                """
                INSERT INTO scam_case_history (
                    report_id, actor_discord_id, action_key, note
                ) VALUES ($1,$2,$3,$4)
                """,
                appeal["report_id"], str(staff_discord_id),
                f"APPEAL_{new_status}", reason.strip())
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key=f"SCAM_APPEAL_{new_status}",
                target_type="SCAM_REPORT",
                target_id=appeal["report_id"],
                reason=reason.strip(), details={"appeal_id": appeal_id})
    return dict(row)


async def submit_intel(
    pool, *, guild_id: int, submitter_discord_id: int, note: str,
    related_report_id: Optional[int] = None,
    subject_discord_id: Optional[int] = None,
    subject_ingame_name: Optional[str] = None,
    subject_ingame_id: Optional[str] = None,
) -> Dict[str, Any]:
    if not note or len(note.strip()) < 10:
        raise ValueError("Share the intel detail (at least 10 characters).")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO kat_intel_submissions (
                guild_id, submitter_discord_id, related_report_id,
                subject_discord_id, subject_ingame_name,
                subject_ingame_id, note
            ) VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING *
            """,
            str(guild_id), str(submitter_discord_id),
            related_report_id,
            str(subject_discord_id) if subject_discord_id else None,
            subject_ingame_name, subject_ingame_id, note.strip())
    return dict(row)


async def review_intel(
    pool, *, guild_id: int, intel_id: int, staff_discord_id: int,
    accept: bool, note: str,
) -> Dict[str, Any]:
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            UPDATE kat_intel_submissions SET status=$3,
                reviewed_by_discord_id=$4, review_note=$5
            WHERE id=$1 AND guild_id=$2 AND status='PENDING'
            RETURNING *
            """,
            intel_id, str(guild_id),
            "ACCEPTED" if accept else "REJECTED",
            str(staff_discord_id), note)
    if row is None:
        raise ValueError("Intel submission not found or already reviewed.")
    return dict(row)
