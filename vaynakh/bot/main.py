"""Discord bot lifecycle and runner."""

from __future__ import annotations

import logging

import discord
from discord import app_commands

from vaynakh.bot.client import DictionaryAPIClient
from vaynakh.bot.commands import register_commands
from vaynakh.bot.config import BotSettings
from vaynakh.bot.storage import BotStorage

logger = logging.getLogger("NoxchoDictionary")


class VaynakhBot(discord.Client):
    """Discord client managing the shared HTTP session and slash-command tree."""

    def __init__(self, settings: BotSettings) -> None:
        # Slash commands do not require the privileged message_content intent.
        super().__init__(intents=discord.Intents.default())
        self.settings = settings
        self.tree = app_commands.CommandTree(self)
        self.api = DictionaryAPIClient(settings.api_url)
        self.storage = BotStorage(
            settings.data_dir,
            enable_message_logging=settings.enable_message_logging,
        )
        register_commands(self.tree, self, self.api, self.storage, self.settings)

    async def setup_hook(self) -> None:
        self.storage.load_user_stats()
        await self.api.start()

        try:
            logger.info("Syncing slash commands...")
            if self.settings.test_guild_id:
                guild = discord.Object(id=self.settings.test_guild_id)
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                logger.info(
                    "Synced %s slash commands to test guild %s",
                    len(synced),
                    self.settings.test_guild_id,
                )
            else:
                synced = await self.tree.sync()
                logger.info("Synced %s slash commands globally", len(synced))
            logger.info("Commands: %s", ", ".join(cmd.name for cmd in synced))
        except Exception as exc:
            logger.exception("Failed to sync commands: %s", exc)

    async def on_ready(self) -> None:
        logger.info("%s is online | API: %s | Data: %s", self.user, self.settings.api_url, self.settings.data_dir)

    async def close(self) -> None:
        self.storage.save_user_stats()
        await self.api.close()
        await super().close()


def run() -> None:
    logging.basicConfig(
        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
        level=logging.INFO,
    )
    settings = BotSettings.from_env()
    if not settings.discord_token:
        print("DISCORD_TOKEN not found.")
        print(f"Create .env here: {settings.env_path}")
        print("Example:\nDISCORD_TOKEN=your_token_here\nAPI_URL=http://127.0.0.1:27016")
        raise SystemExit(1)

    bot = VaynakhBot(settings)
    try:
        logger.info("Starting NoxchoDictionary bot...")
        bot.run(settings.discord_token, log_handler=None)
    except KeyboardInterrupt:
        print("\nBot stopped by user.")
    except discord.LoginFailure:
        print("Invalid Discord token. Check DISCORD_TOKEN in .env.")
    except Exception as exc:
        logger.exception("Failed to start bot: %s", exc)
        raise SystemExit(1) from exc
