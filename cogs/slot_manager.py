import asyncio
import logging
from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands
import config
from core.context import Context

logger = logging.getLogger("ApexReg.SlotManager")


class ClaimSlotModal(discord.ui.Modal, title="🎟️ Claim Scrims Slot"):
    team_name_input = discord.ui.TextInput(
        label="Team Name",
        placeholder="Enter your official team name...",
        min_length=2,
        max_length=30,
        required=True,
    )

    def __init__(self, bot, scrim_id: int):
        super().__init__()
        self.bot = bot
        self.scrim_id = scrim_id

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        scrim = await self.bot.db.get_scrim_by_id(self.scrim_id)
        if not scrim:
            return await interaction.followup.send(
                "❌ Scrim not found or deleted.", ephemeral=True
            )

        if not scrim["is_open"]:
            return await interaction.followup.send(
                "❌ Registration is currently closed.", ephemeral=True
            )

        # Ban check
        if await self.bot.db.is_user_banned(interaction.guild.id, interaction.user.id):
            return await interaction.followup.send(
                "❌ You are banned from claiming slots in this server.", ephemeral=True
            )

        # Existing slot check
        existing = await self.bot.db.get_user_slot(self.scrim_id, interaction.user.id)
        if existing:
            return await interaction.followup.send(
                f"❌ You already have **Slot {existing['slot_num']}** ({existing['team_name']}) in this scrim.",
                ephemeral=True,
            )

        available_slots = scrim["available_slots"]
        if not available_slots:
            return await interaction.followup.send(
                "❌ Sorry, all slots are currently filled!", ephemeral=True
            )

        team_name = f"Team {self.team_name_input.value.strip().title()}"

        # Assign slot
        slot_num = available_slots.pop(0)
        await self.bot.db.assign_slot(
            scrim_id=self.scrim_id,
            slot_num=slot_num,
            user_id=interaction.user.id,
            team_name=team_name,
            members=[interaction.user.id],
        )
        await self.bot.db.update_scrim(self.scrim_id, available_slots=available_slots)

        # Give role
        role = interaction.guild.get_role(scrim["role_id"])
        if role:
            try:
                await interaction.user.add_roles(
                    role, reason=f"Claimed Slot {slot_num}"
                )
            except discord.Forbidden:
                pass

        # Update slotlist
        scrim_cog = self.bot.get_cog("Scrims")
        if scrim_cog:
            scrim["available_slots"] = available_slots
            await scrim_cog.refresh_slotlist(scrim)

        await interaction.followup.send(
            f"✅ **Slot Claimed Successfully!**\n"
            f"**Team:** {team_name}\n"
            f"**Slot:** #{slot_num}\n"
            f"Check <#{scrim['slotlist_channel_id']}> for full slotlist.",
            ephemeral=True,
        )


class PersistentSlotManagerView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    async def get_scrim_for_message(
        self, interaction: discord.Interaction
    ) -> Optional[dict]:
        """Looks up which scrim this panel belongs to."""
        managers = await self.bot.db.get_all_slot_managers()
        for m in managers:
            if m["message_id"] == interaction.message.id:
                return await self.bot.db.get_scrim_by_id(m["scrim_id"])
        return None

    @discord.ui.button(
        label="Claim Slot",
        style=discord.ButtonStyle.green,
        emoji="🎟️",
        custom_id="apex:claim_slot",
    )
    async def claim_slot_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        scrim = await self.get_scrim_for_message(interaction)
        if not scrim:
            return await interaction.response.send_message(
                "❌ Scrim configuration could not be found for this panel.",
                ephemeral=True,
            )

        modal = ClaimSlotModal(self.bot, scrim["id"])
        await interaction.response.send_modal(modal)

    @discord.ui.button(
        label="Cancel Slot",
        style=discord.ButtonStyle.red,
        emoji="❌",
        custom_id="apex:cancel_slot",
    )
    async def cancel_slot_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.defer(ephemeral=True)
        scrim = await self.get_scrim_for_message(interaction)
        if not scrim:
            return await interaction.followup.send(
                "❌ Scrim not found.", ephemeral=True
            )

        user_slot = await self.bot.db.get_user_slot(scrim["id"], interaction.user.id)
        if not user_slot:
            return await interaction.followup.send(
                "❌ You do not have an active slot in this scrim.", ephemeral=True
            )

        slot_num = user_slot["slot_num"]
        team_name = user_slot["team_name"]

        # Delete assigned slot
        await self.bot.db.remove_assigned_slot(scrim["id"], slot_num)

        # Return slot number back to available slots
        available = scrim["available_slots"]
        if slot_num not in available:
            available.append(slot_num)
            available.sort()
            await self.bot.db.update_scrim(scrim["id"], available_slots=available)

        # Remove role
        role = interaction.guild.get_role(scrim["role_id"])
        if role and role in interaction.user.roles:
            try:
                await interaction.user.remove_roles(role, reason="Slot cancelled")
            except discord.Forbidden:
                pass

        # Update slotlist
        scrim_cog = self.bot.get_cog("Scrims")
        if scrim_cog:
            scrim["available_slots"] = available
            await scrim_cog.refresh_slotlist(scrim)

        await interaction.followup.send(
            f"✅ **Slot Cancelled!**\nReleased **Slot #{slot_num}** ({team_name}).",
            ephemeral=True,
        )

    @discord.ui.button(
        label="My Slot",
        style=discord.ButtonStyle.secondary,
        emoji="📋",
        custom_id="apex:my_slot",
    )
    async def my_slot_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.defer(ephemeral=True)
        scrim = await self.get_scrim_for_message(interaction)
        if not scrim:
            return await interaction.followup.send(
                "❌ Scrim not found.", ephemeral=True
            )

        user_slot = await self.bot.db.get_user_slot(scrim["id"], interaction.user.id)
        if not user_slot:
            return await interaction.followup.send(
                f"ℹ️ You do not have any registered slot in **{scrim['name']}**.",
                ephemeral=True,
            )

        embed = discord.Embed(
            title=f"📋 Your Slot in {scrim['name']}",
            color=discord.Color.blue(),
        )
        embed.add_field(name="Slot Number", value=f"#{user_slot['slot_num']}", inline=True)
        embed.add_field(name="Team Name", value=user_slot["team_name"], inline=True)
        embed.add_field(
            name="Slotlist Channel",
            value=f"<#{scrim['slotlist_channel_id']}>",
            inline=False,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


class SlotManager(commands.Cog, name="SlotManager"):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="slotm", fallback="help")
    async def slotm_group(self, ctx: Context):
        """Self-service Slot Manager commands."""
        embed = ctx.embed(
            title="🎟️ Slot Manager System",
            description=(
                "The Slot Manager allows players to self-claim and cancel slots with buttons.\n\n"
                "`/slotm setup <scrim_id> [channel]` - Send persistent button panel\n"
                "`/slotm info <scrim_id>` - Check slot manager status\n"
            ),
        )
        await ctx.send(embed=embed)

    @slotm_group.command(name="setup")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        scrim_id="ID of the scrim to link to this manager",
        channel="Channel to send the interactive panel to (defaults to current channel)",
    )
    async def slotm_setup(
        self,
        ctx: Context,
        scrim_id: int,
        channel: Optional[discord.TextChannel] = None,
    ):
        """Post the self-service Claim / Cancel Slot Manager panel."""
        await ctx.defer()
        target_channel = channel or ctx.channel
        scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        if not scrim:
            return await ctx.error("Scrim not found.")

        embed = discord.Embed(
            title=f"🎟️ {scrim['name']} — Slot Manager",
            description=(
                "Welcome to the **Self-Service Slot Manager**!\n\n"
                "• Click **Claim Slot** to grab an available slot for your team.\n"
                "• Click **Cancel Slot** if your team cannot attend.\n"
                "• Click **My Slot** to check your team's assigned slot number.\n\n"
                f"**Total Slots:** {scrim['total_slots']} | **Format Mentions:** {scrim['required_mentions']}"
            ),
            color=self.bot.color,
        )
        embed.set_footer(text=f"ApexReg Slot Manager • Scrim ID: {scrim_id}")

        view = PersistentSlotManagerView(self.bot)
        panel_msg = await target_channel.send(embed=embed, view=view)

        await self.bot.db.save_slot_manager(
            message_id=panel_msg.id,
            guild_id=ctx.guild.id,
            channel_id=target_channel.id,
            scrim_id=scrim_id,
        )

        await ctx.success(
            f"Successfully posted Slot Manager panel in {target_channel.mention}!"
        )


async def setup(bot):
    await bot.add_cog(SlotManager(bot))

