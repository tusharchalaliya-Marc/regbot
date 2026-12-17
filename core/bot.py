import asyncio
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional
import discord
from discord.ext import commands
import config
from .context import Context
from .database import Database

logger = logging.getLogger("ApexReg.Bot")


class ApexBot(commands.AutoShardedBot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True

        super().__init__(
            command_prefix=self.get_prefix_for_guild,
            intents=intents,
            case_insensitive=True,
            strip_after_prefix=True,
            help_command=None,
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="Scrims & Tournaments | /help",
            ),
        )

        self.db = Database()
        self.color = config.EMBED_COLOR
        self.footer = config.FOOTER_TEXT
        self.prefix_cache: Dict[int, str] = {}
        self.scrim_cache: Dict[int, int] = {}  # reg_channel_id -> scrim_id

    async def get_prefix_for_guild(self, message: discord.Message) -> List[str]:
        if not message.guild:
            return [config.PREFIX]

        guild_id = message.guild.id
        if guild_id in self.prefix_cache:
            p = self.prefix_cache[guild_id]
        else:
            settings = await self.db.get_guild_settings(guild_id)
            p = settings.get("prefix", config.PREFIX)
            self.prefix_cache[guild_id] = p

        return commands.when_mentioned_or(p)(self, message)

    async def get_context(self, message: discord.Message, *, cls=Context) -> Context:
        return await super().get_context(message, cls=cls)

    async def setup_hook(self):
        # 1. Connect to Database
        await self.db.connect()

        # 2. Load all cogs in cogs/ directory
        cogs_dir = Path(__file__).resolve().parent.parent / "cogs"
        for file in cogs_dir.glob("*.py"):
            if not file.name.startswith("_"):
                cog_name = f"cogs.{file.stem}"
                try:
                    await self.load_extension(cog_name)
                    logger.info(f"Loaded extension: {cog_name}")
                except Exception as e:
                    logger.error(
                        f"Failed to load extension {cog_name}: {e}", exc_info=True
                    )

        # 3. Add persistent views (Slot Manager & Secret IDP button views)
        from cogs.slot_manager import PersistentSlotManagerView
        from cogs.idp import PersistentSecretIDPView

        self.add_view(PersistentSlotManagerView(self))
        self.add_view(PersistentSecretIDPView(self))

        # 4. Keep-alive web server for Render / Cloud hosts
        self.loop.create_task(self._start_keepalive_server())

    async def _start_keepalive_server(self):
        try:
            from aiohttp import web
            port = int(os.environ.get("PORT", 8080))
            app = web.Application()
            app.router.add_get("/", lambda r: web.Response(text="ApexReg Bot is Alive & Running 24/7!"))
            app.router.add_get("/ping", lambda r: web.Response(text="Pong!"))
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "0.0.0.0", port)
            await site.start()
            logger.info(f"Keep-alive web server started on port {port}")
        except Exception as e:
            logger.warning(f"Keep-alive server not started: {e}")

    async def on_ready(self):
        logger.info(f"Logged in as {self.user} (ID: {self.user.id})")
        logger.info(f"Serving {len(self.guilds)} guilds with {len(self.shards)} shard(s)")

        # Sync app commands (Slash commands)
        try:
            synced = await self.tree.sync()
            logger.info(f"Successfully synced {len(synced)} slash commands.")
        except Exception as e:
            logger.error(f"Error syncing slash commands: {e}")

    async def close(self):
        logger.info("Closing bot and database connections...")
        await self.db.close()
        await super().close()

