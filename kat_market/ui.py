"""KAT Market design system (V17): one visual language everywhere."""

import discord

VIOLET = discord.Colour.from_rgb(139, 92, 246)
DEEP_PURPLE = discord.Colour.from_rgb(76, 29, 149)
GOLD = discord.Colour.from_rgb(245, 197, 66)
GREEN = discord.Colour.from_rgb(46, 204, 113)
RED = discord.Colour.from_rgb(231, 76, 60)
GREY = discord.Colour.from_rgb(99, 110, 114)
FOOTER = "🐱 KAT Market • Premium Gaming Marketplace"
ROYAL_VIOLET = discord.Colour.from_rgb(124, 58, 237)
SOFT_LAVENDER = discord.Colour.from_rgb(196, 181, 253)
CHARCOAL = discord.Colour.from_rgb(31, 27, 46)
AMBER = discord.Colour.from_rgb(245, 158, 11)
BLUE = discord.Colour.from_rgb(59, 130, 246)
RARITY = {"COMMON": GREY, "UNCOMMON": GREEN, "RARE": BLUE,
          "EPIC": VIOLET, "LEGENDARY": GOLD}


def warning(title, description=None):
    return embed(f"⚠️ {title}", description, AMBER)


def listing_card(title, listing_id, price, category,
                 image=None, status="Available"):
    result = embed(
        f"🏷️ {title}",
        f"`{listing_id}` • {category}\n"
        f"**{int(price):,}** • {status}", ROYAL_VIOLET,
        image=image)
    return result

THEMES = {
    "violet": VIOLET, "neon": discord.Colour.from_rgb(0, 255, 200),
    "royal": GOLD, "dark_elite": discord.Colour.from_rgb(30, 30, 40),
    "default": VIOLET,
}


def embed(title, description=None, colour=VIOLET, thumbnail=None,
          image=None):
    result = discord.Embed(title=title, description=description,
                           colour=colour)
    result.set_footer(text=FOOTER)
    if thumbnail:
        result.set_thumbnail(url=thumbnail)
    if image:
        result.set_image(url=image)
    return result


def success(title, description=None):
    return embed(f"✅ {title}", description, GREEN)


def error(title, description=None):
    return embed(f"❌ {title}", description, RED)


def info(title, description=None):
    return embed(f"ℹ️ {title}", description, VIOLET)


def dashboard(title, description, fields):
    result = embed(title, description, VIOLET)
    for name, value, inline in fields:
        result.add_field(name=name, value=value, inline=inline)
    return result


def xp_bar(xp, level=None, width=12):
    """Level = sqrt(xp/100); bar shows progress to next level."""
    import math
    lvl = level if level is not None else int(math.sqrt(max(xp, 0) / 100)) + 1
    current_floor = 100 * (lvl - 1) ** 2
    next_floor = 100 * lvl ** 2
    span = max(next_floor - current_floor, 1)
    filled = min(width, int(width * (xp - current_floor) / span))
    return lvl, "▰" * filled + "▱" * (width - filled), next_floor - xp


def coins(amount):
    return f"🪙 {int(amount):,} KAT Coins"


def paginate(items, page=0, per_page=8):
    pages = max(1, (len(items) + per_page - 1) // per_page)
    page = max(0, min(page, pages - 1))
    return items[page * per_page:(page + 1) * per_page], page, pages

import random as _random

GREETINGS = [
    "Meow! Welcome back. 🐱",
    "The marketplace is waiting!",
    "Nice to see you, trader!",
    "Your inventory is looking good.",
]
EMPTY_STATES = {
    "cars": "No cars found. Maybe the perfect ride hasn't arrived yet. 🚗",
    "generic": "No items found. Even the cats couldn't find this one. 🐾",
    "shop": "Oops! I couldn't find that shop item. 🐾 Try browsing `/shop`.",
}


def greeting():
    return _random.choice(GREETINGS)


def empty_state(kind="generic"):
    return EMPTY_STATES.get(kind, EMPTY_STATES["generic"])
