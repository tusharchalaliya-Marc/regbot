from datetime import datetime
import logging
import platform
import time
from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands
import config
from core.context import Context

logger = logging.getLogger("ApexReg.Utility")


class Utility(commands.Cog, name="Utility"):
    def __init__(self, bot):
        self.bot = bot
        self.start_time = datetime.utcnow()

    @commands.hybrid_command(name="ping")
    async def ping(self, ctx: Context):
        """Check bot and database latency."""
        t1 = time.perf_counter()
        await self.bot.db._conn.execute("SELECT 1")
        t2 = time.perf_counter()

        ws_latency = round(self.bot.latency * 1000, 2)
        db_latency = round((t2 - t1) * 1000, 2)

        embed = ctx.embed(
            title="🏓 Pong!",
            description=(
                f"📡 **Discord WebSocket:** `{ws_latency} ms`\n"
                f"💾 **SQLite Database:** `{db_latency} ms`"
            ),
        )
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="stats", aliases=["botinfo", "info"])
    async def stats(self, ctx: Context):
        """Display live bot statistics."""
        uptime = datetime.utcnow() - self.start_time
        hours, remainder = divmod(int(uptime.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)
        uptime_str = f"{hours}h {minutes}m {seconds}s"

        total_members = sum(g.member_count or 0 for g in self.bot.guilds)

        embed = ctx.embed(
            title="📊 ApexReg System Statistics",
            description="High-performance esports scrims & tournament registration bot.",
        )
        embed.add_field(name="🌐 Guilds", value=f"`{len(self.bot.guilds)}`", inline=True)
        embed.add_field(name="👥 Total Users", value=f"`{total_members:,}`", inline=True)
        embed.add_field(name="⏱️ Uptime", value=f"`{uptime_str}`", inline=True)
        embed.add_field(
            name="🐍 Python", value=f"`{platform.python_version()}`", inline=True
        )
        embed.add_field(
            name="📦 discord.py", value=f"`{discord.__version__}`", inline=True
        )
        embed.add_field(name="⚡ Shards", value=f"`{len(self.bot.shards)}`", inline=True)

        if self.bot.user.avatar:
            embed.set_thumbnail(url=self.bot.user.avatar.url)

        await ctx.send(embed=embed)

    @commands.hybrid_command(name="prefix")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(new_prefix="New command prefix for this server (e.g. ! or q)")
    async def change_prefix(self, ctx: Context, new_prefix: str):
        """Change the command prefix for this server."""
        if len(new_prefix) > 5:
            return await ctx.error("Prefix cannot be longer than 5 characters.")

        await self.bot.db.update_guild_settings(ctx.guild.id, prefix=new_prefix)
        self.bot.prefix_cache[ctx.guild.id] = new_prefix
        await ctx.success(f"Command prefix updated to: `{new_prefix}`")

    @commands.hybrid_command(name="shutdown", aliases=["stopbot"])
    @commands.is_owner()
    async def shutdown_bot(self, ctx: Context):
        """Safely shuts down the bot (Owner only)."""
        await ctx.success("🛑 **Shutting down bot safely...** Goodbye!")
        await self.bot.close()

    @commands.hybrid_command(name="help")
    async def help_command(self, ctx: Context):
        """Complete command menu and documentation."""
        embed = ctx.embed(
            title="🏆 ApexReg Esports Bot — Commands Guide",
            description=(
                "ApexReg is an open-source, next-gen tournament and scrim registration bot.\n\n"
                "🔹 **Scrims Management (`/scrim`)**\n"
                "• `/scrim setup` — Setup automatic registration channel & slotlist\n"
                "• `/scrim open` — Open registrations & ping notification role\n"
                "• `/scrim close` — Lock registration channel\n"
                "• `/scrim slotlist` — View or refresh real-time slotlist embed\n"
                "• `/scrim clean` — Reset slots, purge messages and remove roles\n"
                "• `/scrim reserve` — Reserve VIP slot for invited teams\n"
                "• `/scrim list` — List all configured scrims\n\n"
                "🔹 **Interactive Slot Manager (`/slotm`)**\n"
                "• `/slotm setup` — Post interactive panel with Claim & Cancel buttons\n\n"
                "🔹 **Room ID & Password (`/idp`)**\n"
                "• `/idp` — Announce Room ID & Password with 1-tap copy buttons & auto-delete timer\n\n"
                "🔹 **Points Table & Leaderboard (`/points`)**\n"
                "• `/points calculate` — Parse scores and generate HD standings graphic\n"
                "• `/points matrix` — View 10-point vs 15-point scoring matrices\n\n"
                "🔹 **Format Testing (`/tagcheck`)**\n"
                "• `/tagcheck set` — Configure practice channel for format validation\n\n"
                "🔹 **Moderation (`/esports` & `/purge`)**\n"
                "• `/esports ban` / `/esports unban` — Ban or unban team leaders from scrims\n"
                "• `/purge <amount>` — Clean messages\n"
                "• `/lock` / `/unlock` — Lock/unlock channels\n"
            ),
        )
        embed.set_footer(text=f"Prefix: {ctx.prefix} • Slash commands supported everywhere!")
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Utility(bot))

