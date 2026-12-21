"""Configuration, branding, and choices for the Vaynakh Dictionary Discord bot."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from discord import app_commands
from dotenv import load_dotenv

from vaynakh.config import BASE_DIR

BRAND_NAME = "NoxchoDictionary"
BRAND_FOOTER = "Noxçiy Abat • Chechen Dictionary"

COLOR_PRIMARY = 0x2ECC71
COLOR_GOLD = 0xF4C542
COLOR_BLUE = 0x3498DB
COLOR_PURPLE = 0x9B59B6
COLOR_RED = 0xE74C3C
COLOR_DARK = 0x111827

ICON_LATIN = "🔤"
ICON_CATEGORY = "🏷️"
ICON_SEARCH = "🔎"
ICON_RANDOM = "🎲"
ICON_STATS = "📊"

SEARCH_MODE_CHOICES: list[app_commands.Choice[str]] = [
    app_commands.Choice(name="Auto / All fields", value="all"),
    app_commands.Choice(name="Chechen Cyrillic", value="chechen"),
    app_commands.Choice(name="Chechen Latin - Noxçiy Abat", value="chechen_latin"),
    app_commands.Choice(name="Any Latin", value="latin"),
    app_commands.Choice(name="English", value="english"),
    app_commands.Choice(name="Russian Cyrillic", value="russian"),
    app_commands.Choice(name="Russian Latin", value="russian_latin"),
]


@dataclass(frozen=True)
class BotSettings:
    discord_token: str
    api_url: str
    test_guild_id: int | None
    admin_user_ids: frozenset[int]
    enable_message_logging: bool
    data_dir: Path
    env_path: Path

    @classmethod
    def from_env(cls) -> "BotSettings":
        env_path = Path(os.getenv("ENV_PATH", str(BASE_DIR / ".env")))
        load_dotenv(dotenv_path=env_path)

        raw_guild = os.getenv("TEST_GUILD_ID", "").strip()
        test_guild_id = int(raw_guild) if raw_guild.isdigit() else None

        admin_ids = frozenset(
            int(part.strip())
            for part in os.getenv("ADMIN_USER_IDS", "").split(",")
            if part.strip().isdigit()
        )

        data_dir = Path(os.getenv("DATA_DIR", str(BASE_DIR / "bot_data")))
        data_dir.mkdir(parents=True, exist_ok=True)

        return cls(
            discord_token=os.getenv("DISCORD_TOKEN", "").strip(),
            api_url=os.getenv("API_URL", "http://127.0.0.1:27016").rstrip("/"),
            test_guild_id=test_guild_id,
            admin_user_ids=admin_ids,
            enable_message_logging=os.getenv("ENABLE_MESSAGE_LOGGING", "false").lower() == "true",
            data_dir=data_dir,
            env_path=env_path,
        )
