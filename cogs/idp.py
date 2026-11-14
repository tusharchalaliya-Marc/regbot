import asyncio
from datetime import datetime, timedelta
import logging
from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands
import config
from core.context import Context

logger = logging.getLogger("ApexReg.IDP")


class IDPQuickCopyView(discord.ui.View):
    def __init__(self, room_id: str, password: str, timeout: float = 3600.0):
        super().__init__(timeout=timeout)
        self.room_id = room_id
        self.password = password

    @discord.ui.button(
        label="Copy Room ID",
        style=discord.ButtonStyle.primary,
        emoji="📋",
    )
    async def copy_id_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.send_message(
            f"```\n{self.room_id}\n```", ephemeral=True
        )

    @discord.ui.button(
        label="Copy Password",
        style=discord.ButtonStyle.secondary,
        emoji="🔑",
    )
    async def copy_pass_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.send_message(
            f"```\n{self.password}\n```", ephemeral=True
        )


class IDPBroadcastModal(discord.ui.Modal, title="🎮 Distribute Room ID & Password"):
    room_id_input = discord.ui.TextInput(
        label="Room ID",
        placeholder="e.g. 1948201",
        min_length=3,
        max_length=30,
        required=True,
    )
    password_input = discord.ui.TextInput(
        label="Password",
        placeholder="e.g. 1234 or pass",
        min_length=1,
        max_length=30,
        required=True,
    )
    map_input = discord.ui.TextInput(
        label="Map Name",
        placeholder="e.g. Erangel, Miramar, Sanhok",
        default="Erangel",
        required=False,
    )
    time_input = discord.ui.TextInput(
        label="Match Time",
        placeholder="e.g. 8:15 PM",
        default="TBD",
        required=False,
    )

    def __init__(self, bot, target_channel: discord.TextChannel, ping_role: Optional[discord.Role] = None, auto_delete: int = 30):
        super().__init__()
        self.bot = bot
        self.target_channel = target_channel
        self.ping_role = ping_role
        self.auto_delete = auto_delete

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        room_id = self.room_id_input.value.strip()
        password = self.password_input.value.strip()
        map_name = self.map_input.value.strip() or "Classic"
        match_time = self.time_input.value.strip() or "TBD"

        embed = discord.Embed(
            title="🎮 Room ID & Password Distribution",
            color=self.bot.color,
            timestamp=datetime.utcnow(),
        )
        embed.add_field(name="🆔 Room ID", value=f"```\n{room_id}\n```", inline=True)
        embed.add_field(name="🔑 Password", value=f"```\n{password}\n```", inline=True)
        embed.add_field(name="🗺️ Map", value=f"**{map_name.title()}**", inline=True)
        embed.add_field(name="⏰ Match Time", value=f"**{match_time}**", inline=True)

        if self.auto_delete > 0:
            expiry_timestamp = int((datetime.utcnow() + timedelta(minutes=self.auto_delete)).timestamp())
            embed.add_field(
                name="⏳ Auto-Deletes In",
                value=f"<t:{expiry_timestamp}:R>",
                inline=True,
            )

        embed.set_footer(
            text="Tap the buttons below to copy ID/Password directly • " + self.bot.footer
        )
        if interaction.guild.icon:
            embed.set_thumbnail(url=interaction.guild.icon.url)

        view = IDPQuickCopyView(room_id, password, timeout=self.auto_delete * 60 if self.auto_delete > 0 else None)
        content = self.ping_role.mention if self.ping_role else None

        sent_msg = await self.target_channel.send(
            content=content,
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions(roles=True),
        )

        if self.auto_delete > 0:
            idp_cog = self.bot.get_cog("IDP")
            if idp_cog:
                self.bot.loop.create_task(
                    idp_cog._schedule_delete(sent_msg, self.auto_delete * 60)
                )

        await interaction.followup.send(
            f"✅ **Room ID & Password successfully broadcasted in {self.target_channel.mention}!**",
            ephemeral=True,
        )


class IDP(commands.Cog, name="IDP"):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="idp_popup", description="Open a popup form to enter Room ID & Password without typing commands")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(
        target_channel="Channel where the ID/Pass embed will be posted",
        ping_role="Role to mention (e.g. @Scrims Role)",
        auto_delete="Minutes until message auto-deletes (default 30)",
    )
    async def idp_popup(
        self,
        interaction: discord.Interaction,
        target_channel: Optional[discord.TextChannel] = None,
        ping_role: Optional[discord.Role] = None,
        auto_delete: int = 30,
    ):
        """Opens a Discord popup modal so you can enter ID & Password easily."""
        channel = target_channel or interaction.channel
        modal = IDPBroadcastModal(self.bot, channel, ping_role, auto_delete)
        await interaction.response.send_modal(modal)

    @app_commands.command(name="idp_dm", description="Send Room ID & Password privately via DM to all registered team leaders")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(
        scrim_id="ID of the scrim",
        room_id="Custom Room ID",
        password="Room Password",
        map_name="Map name (e.g. Erangel)",
        match_time="Match time (e.g. 8:15 PM)",
    )
    async def idp_dm(
        self,
        interaction: discord.Interaction,
        scrim_id: int,
        room_id: str,
        password: str,
        map_name: str = "Classic",
        match_time: str = "TBD",
    ):
        """Send Room ID & Password via private DM to each registered slot leader."""
        await interaction.response.defer(ephemeral=True)

        scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        if not scrim:
            return await interaction.followup.send("❌ Scrim not found.", ephemeral=True)

        slots = await self.bot.db.get_assigned_slots(scrim_id)
        if not slots:
            return await interaction.followup.send("❌ No teams are registered for this scrim yet.", ephemeral=True)

        embed = discord.Embed(
            title=f"🎮 Room ID & Pass — {scrim['name']}",
            description="Here are the credentials for your upcoming match. Do not share outside your team!",
            color=self.bot.color,
            timestamp=datetime.utcnow(),
        )
        embed.add_field(name="🆔 Room ID", value=f"```\n{room_id}\n```", inline=True)
        embed.add_field(name="🔑 Password", value=f"```\n{password}\n```", inline=True)
        embed.add_field(name="🗺️ Map", value=f"**{map_name.title()}**", inline=True)
        embed.add_field(name="⏰ Match Time", value=f"**{match_time}**", inline=True)
        embed.set_footer(text=self.bot.footer)

        view = IDPQuickCopyView(room_id, password, timeout=3600)

        success_count = 0
        fail_count = 0

        for slot in slots:
            member = interaction.guild.get_member(slot["user_id"])
            if member:
                try:
                    slot_embed = embed.copy()
                    slot_embed.set_author(name=f"Assigned Slot: #{slot['slot_num']} ({slot['team_name']})")
                    await member.send(embed=slot_embed, view=view)
                    success_count += 1
                except discord.Forbidden:
                    fail_count += 1

        await interaction.followup.send(
            f"✅ **ID/Password DMed to {success_count} team leaders!**"
            + (f" ({fail_count} failed because their DMs are closed)" if fail_count > 0 else ""),
            ephemeral=True,
        )

    @commands.hybrid_command(
        name="idp",
        aliases=["quickidp", "room"],
        extras={"examples": ["idp 123456 pass123 Erangel 20:00 @Role 30"]},
    )
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(
        room_id="Custom Room ID",
        password="Room Password",
        map_name="Map name (e.g. Erangel, Miramar, Sanhok, Ascent)",
        match_time="Match time (e.g. 8:00 PM)",
        ping_role="Role to mention (e.g. @Scrims Role)",
        auto_delete="Auto delete after minutes (default 30 min, 0 to disable)",
    )
    async def idp(
        self,
        ctx: Context,
        room_id: str,
        password: str,
        map_name: str = "Classic",
        match_time: str = "TBD",
        ping_role: Optional[discord.Role] = None,
        auto_delete: int = 30,
    ):
        """Distribute Room ID & Password with 1-tap copy buttons and auto-delete."""
        # Delete the invoker message to keep ID/pass clean
        if ctx.message:
            try:
                await ctx.message.delete()
            except (discord.Forbidden, discord.NotFound):
                pass

        embed = discord.Embed(
            title="🎮 Room ID & Password Distribution",
            color=self.bot.color,
            timestamp=datetime.utcnow(),
        )

        embed.add_field(name="🆔 Room ID", value=f"```\n{room_id}\n```", inline=True)
        embed.add_field(name="🔑 Password", value=f"```\n{password}\n```", inline=True)
        embed.add_field(name="🗺️ Map", value=f"**{map_name.title()}**", inline=True)
        embed.add_field(name="⏰ Match Time", value=f"**{match_time}**", inline=True)

        if auto_delete > 0:
            expiry_timestamp = int((datetime.utcnow() + timedelta(minutes=auto_delete)).timestamp())
            embed.add_field(
                name="⏳ Auto-Deletes In",
                value=f"<t:{expiry_timestamp}:R>",
                inline=True,
            )

        embed.set_footer(
            text="Tap the buttons below to copy ID/Password directly • " + self.bot.footer
        )
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)

        view = IDPQuickCopyView(room_id, password, timeout=auto_delete * 60 if auto_delete > 0 else None)

        content = ping_role.mention if ping_role else None
        sent_msg = await ctx.send(
            content=content,
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions(roles=True),
        )

        if auto_delete > 0:
            self.bot.loop.create_task(
                self._schedule_delete(sent_msg, auto_delete * 60)
            )

    async def _schedule_delete(self, message: discord.Message, delay: int):
        await asyncio.sleep(delay)
        try:
            await message.delete()
        except (discord.NotFound, discord.Forbidden):
            pass


async def setup(bot):
    await bot.add_cog(IDP(bot))

