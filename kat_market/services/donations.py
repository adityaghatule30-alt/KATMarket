"""Dual donation center (V41): INR UPI + Grand Mobile GC.

Separate ledgers/leaderboards. Screenshot/UTR alone never
confirms — staff verify against actual receipt.
"""

import io
import os
from urllib.parse import quote


def upi_id() -> str:
    return os.getenv("KAT_DONATION_UPI_ID", "").strip()


def upi_uri(amount_inr: int) -> str:
    if int(amount_inr) < 10:
        raise ValueError("Minimum donation is ₹10.")
    if not upi_id():
        raise ValueError(
            "Donation UPI not configured by Global Creator.")
    return (f"upi://pay?pa={quote(upi_id())}"
            f"&am={int(amount_inr)}&cu=INR"
            f"&tn={quote('KAT Market Donation')}")


def upi_qr_png(amount_inr: int) -> bytes:
    import qrcode
    image = qrcode.make(upi_uri(amount_inr))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


async def leaderboard(pool, *, kind="INR", limit=10):
    table = "donations" if kind == "INR" else "game_cash_donations"
    amount_col = "amount" if kind == "INR" else "amount_gc"
    try:
        rows = await pool.fetch(
            f"SELECT donor_discord_id, SUM({amount_col}) AS total, "
            f"COUNT(*) AS donations FROM {table} "
            "WHERE status='CONFIRMED' AND is_anonymous=FALSE "
            "GROUP BY donor_discord_id ORDER BY total DESC "
            "LIMIT $1", limit)
    except Exception:
        return []
    return [dict(r) for r in rows]
