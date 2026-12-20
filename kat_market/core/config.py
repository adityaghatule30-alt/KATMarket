import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
    GUILD_ID = os.getenv("GUILD_ID")

    @classmethod
    def validate(cls):
        if not cls.DISCORD_TOKEN:
            raise RuntimeError("DISCORD_TOKEN is missing from your .env file")

    @classmethod
    def get_guild_id(cls):
        if not cls.GUILD_ID:
            return None
        try:
            return int(cls.GUILD_ID)
        except ValueError:
            raise RuntimeError(
                "GUILD_ID in your .env file must be a number."
            ) from None
