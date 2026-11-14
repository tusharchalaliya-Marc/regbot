import asyncio
import logging
from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands
import config
from core.context import Context

logger = logging.getLogger("ApexReg.TagCheck")


class TagCheck(commands.Cog, name="TagCheck"):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener("on_message")
    async def on_tagcheck_message(self, message: discord.Message):
        """Validates team formats in designated tagcheck channels."""
        if not message.guild or message.author.bot:
            return

        cfg_channel = await self.bot.db.get_tagcheck_channel(message.channel.id)
        if not cfg_channel:
            return

        required_mentions = cfg_channel["required_mentions"]
        delete_after = cfg_channel["delete_after"]
        valid_mentions = [m for m in message.mentions if not m.bot]

        # Check for bot mentions
        if any(m.bot for m in message.mentions):
            await message.add_reaction(config.CROSS_EMOJI)
            warn = await message.reply(
                f"{config.CROSS_EMOJI} **Bot mentions are not allowed!**",
            )
            if delete_after > 0:
                await asyncio.sleep(delete_after)
                try:
                    await message.delete()
                    await warn.delete()
                except Exception:
                    pass
            return

        # Check mention count
        if len(valid_mentions) < required_mentions:
            await message.add_reaction(config.CROSS_EMOJI)
            warn = await message.reply(
                f"{config.CROSS_EMOJI} **Format Incomplete!** Found `{len(valid_mentions)}/{required_mentions}` player mentions.",
            )
            if delete_after > 0:
                await asyncio.sleep(delete_after)
                try:
                    await message.delete()
                    await warn.delete()
                except Exception:
                    pass
            return

        # Success format check
        await message.add_reaction(config.CHECK_EMOJI)
        resp = await message.reply(
            f"{config.CHECK_EMOJI} **Format Approved!** {len(valid_mentions)} valid player mentions found. Ready for registration!",
        )

        if delete_after > 0:
            await asyncio.sleep(delete_after)
            try:
                await message.delete()
                await resp.delete()
            except Exception:
                pass

    @commands.hybrid_group(name="tagcheck", aliases=["tc"], fallback="help")
    async def tagcheck_group(self, ctx: Context):
        """TagCheck channel setup and verification commands."""
        embed = ctx.embed(
            title="🏷️ TagCheck System",
            description=(
                "TagCheck channels allow teams to test their registration format before registration opens.\n\n"
                "`/tagcheck set [channel] [required_mentions] [delete_after]` - Setup tagcheck channel\n"
                "`/tagcheck remove [channel]` - Remove tagcheck channel\n"
                "`/tagcheck info` - View current tagcheck channels\n"
            ),
        )
        await ctx.send(embed=embed)

    @tagcheck_group.command(name="set")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(
        channel="Channel to monitor for format tests",
        required_mentions="Number of mentions required (default 4)",
        delete_after="Auto-delete messages after seconds (default 10s, 0 to disable)",
    )
    async def tagcheck_set(
        self,
        ctx: Context,
        channel: Optional[discord.TextChannel] = None,
        required_mentions: int = 4,
        delete_after: int = 10,
    ):
        """Set a channel as a format check testing channel."""
        target = channel or ctx.channel
        await self.bot.db.set_tagcheck_channel(
            channel_id=target.id,
            guild_id=ctx.guild.id,
            required_mentions=required_mentions,
            delete_after=delete_after,
        )

        embed = ctx.embed(
            title="✅ TagCheck Channel Configured",
            description=(
                f"**Channel:** {target.mention}\n"
                f"**Required Mentions:** {required_mentions}\n"
                f"**Auto-Delete Delay:** {delete_after} seconds\n\n"
                f"Teams can now type their registration format in {target.mention} to test it!"
            ),
        )
        await ctx.send(embed=embed)

    @tagcheck_group.command(name="remove")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Channel to remove from tagcheck")
    async def tagcheck_remove(
        self, ctx: Context, channel: Optional[discord.TextChannel] = None
    ):
        """Remove a channel from tagcheck."""
        target = channel or ctx.channel
        removed = await self.bot.db.remove_tagcheck_channel(target.id)
        if removed:
            await ctx.success(f"Removed {target.mention} from TagCheck channels.")
        else:
            await ctx.error(f"{target.mention} was not a TagCheck channel.")


async def setup(bot):
    await bot.add_cog(TagCheck(bot))

