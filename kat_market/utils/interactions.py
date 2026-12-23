"""Shared Discord interaction reliability helpers (V25).

Discord requires the first acknowledgement of an interaction within
~3 seconds. Slow callbacks (database, storage, external APIs) must
defer first, then edit the original response or send a follow-up.

These helpers make that pattern safe and uniform:

- ``safe_defer`` no-ops when the interaction is already acknowledged
  (duplicate-ack / error 40060 prevention).
- ``safe_respond`` / ``safe_edit_original`` / ``safe_followup`` pick
  the correct response method for the interaction's current state.
- Expired interactions (``NotFound`` code 10062, "Unknown
  interaction") are logged once, remembered, and never retried with
  the same dead token.
- ``Forbidden`` / ``HTTPException`` / unexpected errors are logged
  with context, never silently swallowed.

Nothing here defers modal-opening or autocomplete interactions:
callers must still use ``response.send_modal`` as the acknowledgement
for modals, and autocomplete has its own response type.
"""

import logging
import time
from collections import Counter, OrderedDict

import discord
from discord import app_commands

logger = logging.getLogger("kat_market.interactions")

# In-memory diagnostics (reset on restart; surfaced via /ops health
# and /kat diagnose_commands). No tokens or PII are recorded.
METRICS = Counter()
FAILURES_BY_NAME = Counter()
_ACK_LATENCY_BUCKETS = Counter()

# Bounded memory of dead (10062) and already-error-notified
# interaction ids so we never retry a dead token or send two error
# messages for one interaction.
_MAX_TRACKED = 512
_dead_interactions = OrderedDict()
_error_notified = OrderedDict()
_defer_style = OrderedDict()  # interaction id -> 'thinking'|'plain'


def _remember(store, interaction_id):
    if interaction_id is None:
        return
    store[interaction_id] = True
    store.move_to_end(interaction_id)
    while len(store) > _MAX_TRACKED:
        store.popitem(last=False)


def _context(interaction, name=None):
    command = getattr(interaction, "command", None)
    label = name or getattr(command, "qualified_name", None) \
        or getattr(command, "name", None) or "interaction"
    return (f"{label} guild={getattr(interaction, 'guild_id', None)} "
            f"interaction={getattr(interaction, 'id', None)}")


def is_expired_interaction(exc) -> bool:
    """True for Discord error 10062 (Unknown interaction)."""
    return isinstance(exc, discord.NotFound) and \
        getattr(exc, "code", None) == 10062


def _record_dead(interaction, name, exc):
    iid = getattr(interaction, "id", None)
    if iid in _dead_interactions:
        return
    _remember(_dead_interactions, iid)
    METRICS["expired_10062"] += 1
    FAILURES_BY_NAME[name or "interaction"] += 1
    logger.warning(
        "[KAT] Expired interaction (10062) in %s: %s. "
        "The acknowledgement deadline was missed or the token is "
        "invalid; not retrying.", _context(interaction, name), exc)


def _is_dead(interaction):
    return getattr(interaction, "id", None) in _dead_interactions


def _record_ack_latency(interaction, name):
    created = getattr(interaction, "created_at", None)
    if created is None:
        return
    try:
        latency = time.time() - created.timestamp()
    except Exception:
        return
    if latency < 0:
        return
    bucket = ("<0.5s" if latency < 0.5 else
              "0.5-1s" if latency < 1 else
              "1-2s" if latency < 2 else
              "2-3s" if latency < 3 else ">3s")
    _ACK_LATENCY_BUCKETS[bucket] += 1
    if latency > 2:
        METRICS["slow_ack_over_2s"] += 1
        logger.warning(
            "[KAT] Slow interaction acknowledgement %.2fs in %s "
            "(deadline ~3s).", latency, _context(interaction, name))


async def safe_defer(interaction, *, ephemeral=False, thinking=True,
                     name=None) -> bool:
    """Acknowledge promptly if not already acknowledged.

    Returns True if this call deferred, False if the interaction was
    already acknowledged or is expired. For component callbacks that
    will edit their message, pass ``thinking=False`` (plain defer).
    Never use before ``send_modal`` or in autocomplete.
    """
    if _is_dead(interaction):
        return False
    if interaction.response.is_done():
        METRICS["duplicate_ack_prevented"] += 1
        return False
    try:
        await interaction.response.defer(
            ephemeral=ephemeral, thinking=thinking)
    except discord.InteractionResponded:
        METRICS["duplicate_ack_prevented"] += 1
        return False
    except discord.NotFound as exc:
        if is_expired_interaction(exc):
            _record_dead(interaction, name, exc)
            return False
        logger.exception("[KAT] Defer failed in %s",
                         _context(interaction, name))
        raise
    _remember(_defer_style, getattr(interaction, "id", None))
    _defer_style[getattr(interaction, "id", None)] = \
        "thinking" if thinking else "plain"
    METRICS["deferred"] += 1
    _record_ack_latency(interaction, name)
    return True


async def _guarded(interaction, name, coro_factory):
    if _is_dead(interaction):
        return None
    try:
        return await coro_factory()
    except discord.InteractionResponded:
        METRICS["duplicate_ack_prevented"] += 1
        logger.warning(
            "[KAT] Duplicate initial response prevented in %s.",
            _context(interaction, name))
        return None
    except discord.NotFound as exc:
        if is_expired_interaction(exc):
            _record_dead(interaction, name, exc)
            return None
        logger.exception("[KAT] Response failed in %s",
                         _context(interaction, name))
        raise
    except (discord.Forbidden, discord.HTTPException):
        FAILURES_BY_NAME[name or "interaction"] += 1
        logger.exception("[KAT] Discord API error responding in %s",
                         _context(interaction, name))
        raise


def _content_kwargs(args, kwargs):
    """discord.py edit methods are keyword-only for content."""
    if args:
        if len(args) > 1:
            raise TypeError("Too many positional arguments.")
        kwargs.setdefault("content", args[0])
    return kwargs


async def safe_edit_original(interaction, *args, name=None, **kwargs):
    """Edit the (deferred) original response. No ephemeral kwarg:
    visibility was fixed at defer/send time."""
    kwargs.pop("ephemeral", None)
    kwargs = _content_kwargs(args, kwargs)
    return await _guarded(
        interaction, name,
        lambda: interaction.edit_original_response(**kwargs))


async def safe_edit_message(interaction, *args, name=None, **kwargs):
    """Edit the component message whether or not we deferred.

    Unacknowledged: response.edit_message (the ack itself).
    Already deferred (plain): edit_original_response.
    """
    kwargs.pop("ephemeral", None)
    if interaction.response.is_done():
        return await safe_edit_original(
            interaction, *args, name=name, **kwargs)
    _record_ack_latency(interaction, name)
    kwargs = _content_kwargs(args, kwargs)
    return await _guarded(
        interaction, name,
        lambda: interaction.response.edit_message(**kwargs))


async def safe_followup(interaction, *args, name=None, **kwargs):
    kwargs.setdefault("ephemeral", True)
    return await _guarded(
        interaction, name,
        lambda: interaction.followup.send(*args, **kwargs))


async def safe_respond(interaction, *args, mode="auto",
                       ephemeral=True, name=None, **kwargs):
    """Respond using the correct method for the current state.

    mode="auto": initial send if unacknowledged, otherwise edit the
    original (deferred) response. mode="followup": always a
    follow-up (use when the original message must not be replaced).
    mode="edit": always edit original. mode="initial": always the
    initial response (raises/behaves like send_message if repeated,
    guarded against 10062/40060).
    """
    if mode == "followup":
        return await safe_followup(
            interaction, *args, name=name, ephemeral=ephemeral,
            **kwargs)
    if mode == "edit":
        return await safe_edit_original(
            interaction, *args, name=name, **kwargs)
    if mode == "initial" or not interaction.response.is_done():
        _record_ack_latency(interaction, name)
        return await _guarded(
            interaction, name,
            lambda: interaction.response.send_message(
                *args, ephemeral=ephemeral, **kwargs))
    return await safe_edit_original(
        interaction, *args, name=name, **kwargs)


async def safe_error(interaction, message=None, *, embed=None,
                     ephemeral=True, mode="auto", name=None) -> bool:
    """Send exactly one user-facing error for this interaction."""
    iid = getattr(interaction, "id", None)
    if iid in _error_notified or _is_dead(interaction):
        return False
    _remember(_error_notified, iid)
    METRICS["error_notifications"] += 1
    if mode == "auto" and interaction.response.is_done() and \
            _defer_style.get(getattr(interaction, "id", None)) == "plain":
        # Plain component defer: editing the original would clobber
        # the component message; send an ephemeral follow-up instead.
        mode = "followup"
    kwargs = {}
    if embed is not None:
        kwargs["embed"] = embed
    args = (message,) if message is not None else ()
    try:
        await safe_respond(interaction, *args, mode=mode,
                           ephemeral=ephemeral, name=name, **kwargs)
    except Exception:
        # Error handler must never raise a second exception.
        logger.exception("[KAT] safe_error failed")
        return False
    return True


def classify_error(error):
    """Map an exception to (category, friendly_message_or_None)."""
    if isinstance(error, app_commands.CommandInvokeError):
        error = error.original
    if is_expired_interaction(error):
        return "expired_10062", None
    if isinstance(error, discord.InteractionResponded):
        return "already_acknowledged_40060", None
    if isinstance(error, app_commands.CommandOnCooldown):
        return "cooldown", (
            f"⏳ Slow down — try again in "
            f"{error.retry_after:.0f}s.")
    if isinstance(error, app_commands.CheckFailure):
        return "check_failure", \
            "⛔ You don't have permission to do that here."
    if isinstance(error, app_commands.TransformerError):
        return "bad_input", \
            "⚠️ I couldn't understand that value. Please check " \
            "the option and try again."
    if isinstance(error, discord.Forbidden):
        return "forbidden", (
            "⛔ I don't have permission to do that. Ask a server "
            "admin to check my role permissions.")
    if isinstance(error, discord.HTTPException):
        if getattr(error, "status", None) == 429:
            return "rate_limited", \
                "⏳ Discord is rate-limiting me. Please retry " \
                "in a moment."
        return "discord_http", \
            "⚠️ Discord had a hiccup. Please try again."
    if isinstance(error, discord.NotFound):
        return "not_found", \
            "⚠️ That message or channel no longer exists."
    return "unexpected", (
        "⚠️ Something went wrong on my side. Please try again; "
        "if it keeps happening, tell staff what you clicked.")


async def handle_interaction_error(interaction, error, *, name=None):
    """Central handler shared by command tree, views and modals.

    Logs the real failure (with traceback for unexpected errors),
    sends at most one friendly message, and never retries a dead
    (10062) interaction token. Returns the error category.
    """
    original = error.original if isinstance(
        error, app_commands.CommandInvokeError) else error
    category, friendly = classify_error(error)
    METRICS[f"error_{category}"] += 1
    FAILURES_BY_NAME[name or "interaction"] += 1
    if category == "expired_10062":
        _record_dead(interaction, name, original)
        return category
    if category in ("unexpected", "discord_http", "forbidden",
                    "not_found"):
        logger.exception(
            "[KAT] Interaction error (%s) in %s",
            category, _context(interaction, name),
            exc_info=original)
    else:
        logger.warning(
            "[KAT] Interaction error (%s) in %s: %s",
            category, _context(interaction, name), original)
    if friendly:
        # safe_error "auto": edits a deferred thinking response,
        # follow-up after a plain component defer, initial send
        # otherwise; exactly one message per interaction.
        await safe_error(interaction, friendly, name=name)
    return category


def metrics_lines():
    """Human-readable diagnostics for authorised ops commands."""
    lines = [
        f"Deferred acks: {METRICS['deferred']}",
        f"Slow acks (>2s): {METRICS['slow_ack_over_2s']}",
        f"Expired interactions (10062): "
        f"{METRICS['expired_10062']}",
        f"Duplicate acks prevented: "
        f"{METRICS['duplicate_ack_prevented']}",
        f"Error notifications sent: "
        f"{METRICS['error_notifications']}",
    ]
    if _ACK_LATENCY_BUCKETS:
        lines.append("Ack latency: " + ", ".join(
            f"{k}={v}" for k, v in
            sorted(_ACK_LATENCY_BUCKETS.items())))
    errors = {k[6:]: v for k, v in METRICS.items()
              if k.startswith("error_") and k != "error_notifications"}
    if errors:
        lines.append("Errors by type: " + ", ".join(
            f"{k}={v}" for k, v in sorted(errors.items())))
    if FAILURES_BY_NAME:
        top = FAILURES_BY_NAME.most_common(5)
        lines.append("Top failing callbacks: " + ", ".join(
            f"{k}={v}" for k, v in top))
    return lines


class KATView(discord.ui.View):
    """View base: component failures get one friendly error + log
    instead of dying silently in discord.py's default handler."""

    async def on_error(self, interaction, error, item):
        await handle_interaction_error(
            interaction, error,
            name=f"{type(self).__name__}.{getattr(item, 'custom_id', None) or type(item).__name__}")


class KATModal(discord.ui.Modal):
    """Modal base with the same central error handling."""

    async def on_error(self, interaction, error):
        await handle_interaction_error(
            interaction, error, name=type(self).__name__)
