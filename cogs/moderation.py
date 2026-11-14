import logging
from typing import Optional, Union
import discord
from discord import app_commands
from discord.ext import commands
import config
from core.context import Context

logger = logging.getLogger("ApexReg.Moderation")


class Moderation(commands.Cog, name="Moderation"):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="esports", fallback="help")
    async def esports_mod_group(self, ctx: Context):
        """Esports server moderation commands."""
        embed = ctx.embed(
            title="🛡️ Esports Moderation",
            description=(
                "`/esports ban @user [reason]` - Ban a team/user from all scrims\n"
                "`/esports unban @user` - Unban a team/user from scrims\n"
                "`/esports bans` - View all banned teams/users\n"
                "`/purge <amount>` - Bulk delete messages in channel\n"
                "`/lock [channel]` - Lock down a channel\n"
                "`/unlock [channel]` - Unlock a channel\n"
            ),
        )
        await ctx.send(embed=embed)

    @esports_mod_group.command(name="ban")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(
        user="Member to ban from registering for scrims",
        reason="Reason for the ban (e.g. no-show, fake registration, toxic behavior)",
    )
    async def esports_ban(
        self, ctx: Context, user: discord.Member, reason: str = "Rule violation"
    ):
        """Ban a player/leader from registering in scrims."""
        is_banned = await self.bot.db.is_user_banned(ctx.guild.id, user.id)
        if is_banned:
            return await ctx.warn(f"{user.mention} is already banned from scrims.")

        await self.bot.db.ban_user(
            guild_id=ctx.guild.id,
            user_id=user.id,
            reason=reason,
            banned_by=ctx.author.id,
        )

        embed = ctx.embed(
            title="🚫 Esports Ban Issued",
            description=(
                f"**User:** {user.mention} (`{user.id}`)\n"
                f"**Reason:** {reason}\n"
                f"**Staff:** {ctx.author.mention}\n"
            ),
            color=discord.Color.red(),
        )
        await ctx.send(embed=embed)

    @esports_mod_group.command(name="unban")
    @commands.has_permissions(manage_roles=True)
    @app_commands.describe(user="Member to unban from scrims")
    async def esports_unban(self, ctx: Context, user: discord.Member):
        """Unban a player/leader from scrims."""
        removed = await self.bot.db.unban_user(ctx.guild.id, user.id)
        if removed:
            await ctx.success(f"Successfully unbanned {user.mention} from scrims.")
        else:
            await ctx.warn(f"{user.mention} was not banned from scrims.")

    @esports_mod_group.command(name="bans")
    @commands.has_permissions(manage_roles=True)
    async def esports_bans(self, ctx: Context):
        """View list of all banned users/teams."""
        bans = await self.bot.db.get_banned_users(ctx.guild.id)
        if not bans:
            return await ctx.info("No users are currently banned from scrims.")

        embed = ctx.embed(title=f"🚫 Banned Teams & Users ({len(bans)})")
        lines = []
        for idx, b in enumerate(bans[:25], start=1):
            user = ctx.guild.get_member(b["user_id"])
            tag = user.mention if user else f"User ID `{b['user_id']}`"
            lines.append(f"`{idx:02d}.` {tag} — *{b['reason']}*")

        embed.description = "\n".join(lines)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="purge", aliases=["clear"])
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(
        amount="Number of messages to delete (1-100)",
        user="Only delete messages from this user (optional)",
    )
    async def purge(
        self,
        ctx: Context,
        amount: int = 10,
        user: Optional[discord.Member] = None,
    ):
        """Delete multiple messages from the channel."""
        amount = max(1, min(amount, 100))

        def check(m):
            if m.pinned:
                return False
            if user:
                return m.author.id == user.id
            return True

        if ctx.interaction:
            await ctx.defer(ephemeral=True)
        else:
            try:
                await ctx.message.delete()
            except Exception:
                pass

        deleted = await ctx.channel.purge(limit=amount, check=check)

        msg = f"🧹 Successfully deleted **{len(deleted)}** messages."
        if ctx.interaction:
            await ctx.send(msg, ephemeral=True)
        else:
            sent = await ctx.send(msg)
            await sent.delete(delay=5)

    @commands.hybrid_command(name="lock")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Channel to lock (defaults to current)")
    async def lock_channel(
        self, ctx: Context, channel: Optional[discord.TextChannel] = None
    ):
        """Lock down a channel to prevent regular members from sending messages."""
        target = channel or ctx.channel
        overwrites = target.overwrites_for(ctx.guild.default_role)
        overwrites.send_messages = False
        await target.set_permissions(
            ctx.guild.default_role, overwrite=overwrites, reason=f"Locked by {ctx.author}"
        )
        await ctx.success(f"🔒 {target.mention} has been locked.")

    @commands.hybrid_command(name="unlock")
    @commands.has_permissions(manage_channels=True)
    @app_commands.describe(channel="Channel to unlock (defaults to current)")
    async def unlock_channel(
        self, ctx: Context, channel: Optional[discord.TextChannel] = None
    ):
        """Unlock a previously locked channel."""
        target = channel or ctx.channel
        overwrites = target.overwrites_for(ctx.guild.default_role)
        overwrites.send_messages = True
        await target.set_permissions(
            ctx.guild.default_role,
            overwrite=overwrites,
            reason=f"Unlocked by {ctx.author}",
        )
        await ctx.success(f"🔓 {target.mention} has been unlocked.")


async def setup(bot):
    await bot.add_cog(Moderation(bot))

