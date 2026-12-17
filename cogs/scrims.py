import asyncio
from datetime import datetime, timedelta
import json
import logging
import re
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo
import discord
from discord import app_commands
from discord.ext import commands, tasks
import config
from core.context import Context

logger = logging.getLogger("ApexReg.Scrims")


def get_local_now() -> datetime:
    """Returns current datetime in the configured timezone (default Asia/Kolkata)."""
    try:
        return datetime.now(ZoneInfo(config.TIMEZONE))
    except Exception:
        return datetime.now()


def parse_time_input(time_str: str) -> Optional[str]:
    """Converts 12-hour or 24-hour time string to HH:MM format."""
    time_str = time_str.strip().upper()
    formats = ["%I:%M %p", "%I:%M%p", "%I %p", "%I%p", "%H:%M", "%H"]
    for fmt in formats:
        try:
            dt = datetime.strptime(time_str, fmt)
            return dt.strftime("%H:%M")
        except ValueError:
            pass
    return None


def calculate_schedule_from_match(
    match_time_str: str, open_before_minutes: int = 60
) -> Optional[Tuple[str, str, str]]:
    """
    Given a match time (e.g. '3:00 PM' or '15:00'), returns (open_hm, close_hm, match_hm).
    By default opens 60 minutes (1 hour) before match_time and closes at match_time.
    """
    match_hm = parse_time_input(match_time_str)
    if not match_hm:
        return None
    match_dt = datetime.strptime(match_hm, "%H:%M")
    open_dt = match_dt - timedelta(minutes=open_before_minutes)
    return open_dt.strftime("%H:%M"), match_hm, match_hm


def extract_team_name(message: discord.Message) -> str:
    """Extracts team name from registration format."""
    content = message.content
    # Try finding patterns like "team name: xxx", "team: xxx", "lineup: xxx"
    match = re.search(
        r"(?:team\s*name|team|lineup|clan)\s*[:=\-]?\s*([^\n\r<@>]+)",
        content,
        re.IGNORECASE,
    )
    if match:
        name = match.group(1).strip()
        # Clean special chars or emojis
        cleaned = re.sub(r"[^\w\s\-\.\_]", "", name).strip()
        if cleaned:
            return f"Team {cleaned.title()}"

    # Fallback to author's display name
    clean_author = re.sub(r"[^\w\s]", "", message.author.display_name).strip()
    return f"Team {clean_author.title() or 'Player'}"


class Scrims(commands.Cog, name="Scrims"):
    def __init__(self, bot):
        self.bot = bot
        self._reg_lock = asyncio.Lock()
        self._already_opened_today = set()
        self._already_closed_today = set()
        self._last_checked_date = None
        self.scrim_timer_task.start()

    def cog_unload(self):
        self.scrim_timer_task.cancel()

    @tasks.loop(seconds=30)
    async def scrim_timer_task(self):
        """Checks every 30 seconds for scheduled auto-open (1 hr before) and auto-close."""
        now = get_local_now()
        current_hm = now.strftime("%H:%M")
        today_date = now.strftime("%Y-%m-%d")

        if self._last_checked_date != today_date:
            self._already_opened_today.clear()
            self._already_closed_today.clear()
            self._last_checked_date = today_date

        try:
            scheduled_scrims = await self.bot.db.get_all_scrims_with_open_time()
            for scrim in scheduled_scrims:
                # 1. Auto-Open at scheduled open_time (e.g., 1 hr before match)
                if scrim.get("open_time") == current_hm and not scrim["is_open"]:
                    trigger_key = f"{scrim['id']}:{today_date}:{current_hm}"
                    if trigger_key not in self._already_opened_today:
                        self._already_opened_today.add(trigger_key)
                        logger.info(
                            f"Auto-opening scrim {scrim['name']} (ID: {scrim['id']}) at {current_hm}"
                        )
                        if scrim.get("auto_clean", 1):
                            await self.clean_scrim_internal(scrim)
                            scrim = await self.bot.db.get_scrim_by_id(scrim["id"])
                        if scrim:
                            await self.open_scrim_internal(scrim)

                # 2. Auto-Close at scheduled close_time (e.g., match time)
                if scrim.get("close_time") == current_hm and scrim["is_open"]:
                    close_key = f"{scrim['id']}:{today_date}:{current_hm}"
                    if close_key not in self._already_closed_today:
                        self._already_closed_today.add(close_key)
                        logger.info(
                            f"Auto-closing scrim {scrim['name']} (ID: {scrim['id']}) at {current_hm}"
                        )
                        await self.close_scrim_internal(
                            scrim, reason="Scheduled Match Time Reached"
                        )
        except Exception as e:
            logger.error(f"Error in scrim timer task: {e}")

    @scrim_timer_task.before_loop
    async def before_scrim_timer_task(self):
        await self.bot.wait_until_ready()

    async def build_slotlist_embed(self, scrim: Dict) -> discord.Embed:
        """Constructs an aesthetic slotlist embed."""
        scrim_id = scrim["id"]
        assigned = await self.bot.db.get_assigned_slots(scrim_id)
        reserved = await self.bot.db.get_reserved_slots(scrim_id)

        # Map slot_num -> text
        slots_map: Dict[int, str] = {}

        # Fill reserved slots
        for res in reserved:
            slots_map[res["slot_num"]] = f"[RESERVED] {res['team_name']}"

        # Fill assigned slots
        for slot in assigned:
            slots_map[slot["slot_num"]] = slot["team_name"]

        start = scrim["start_slot"]
        total = scrim["total_slots"]

        lines = []
        for num in range(start, start + total):
            if num in slots_map:
                lines.append(f"Slot {num:02d} : {slots_map[num]}")
            else:
                lines.append(f"Slot {num:02d} : Available")

        status_text = "🟢 REGISTRATION OPEN" if scrim["is_open"] else "🔴 REGISTRATION CLOSED"
        desc = (
            f"**Status:** {status_text}\n"
            f"**Total Slots:** {total} | **Available:** {len(scrim['available_slots'])}\n"
            f"```css\n" + "\n".join(lines) + "\n```"
        )

        embed = discord.Embed(
            title=f"🏆 {scrim['name']} Slotlist",
            description=desc,
            color=self.bot.color,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text=f"ApexReg Scrims • Scrim ID: {scrim_id}")
        return embed

    async def refresh_slotlist(self, scrim: Dict):
        """Updates the existing slotlist message in the slotlist channel."""
        slotlist_channel = self.bot.get_channel(scrim["slotlist_channel_id"])
        if not slotlist_channel or not scrim["slotlist_message_id"]:
            return

        embed = await self.build_slotlist_embed(scrim)
        try:
            msg = await slotlist_channel.fetch_message(scrim["slotlist_message_id"])
            await msg.edit(embed=embed)
        except (discord.NotFound, discord.Forbidden):
            # Message might have been deleted, send a new one
            try:
                new_msg = await slotlist_channel.send(embed=embed)
                await self.bot.db.update_scrim(
                    scrim["id"], slotlist_message_id=new_msg.id
                )
            except Exception as e:
                logger.error(f"Failed to post slotlist: {e}")

    @commands.Cog.listener("on_message")
    async def on_scrim_registration(self, message: discord.Message):
        """Listens for registration messages in designated scrim channels."""
        if not message.guild or message.author.bot:
            return

        # Check if the channel is a registered scrim registration channel
        scrim = await self.bot.db.get_scrim_by_reg_channel(message.channel.id)
        if not scrim:
            return

        # Check if scrim is open
        if not scrim["is_open"]:
            await message.add_reaction(config.CROSS_EMOJI)
            warn_msg = await message.reply(
                f"{config.CROSS_EMOJI} **Registration is currently closed!**",
                delete_after=7,
            )
            return

        # Check if sender is banned
        if await self.bot.db.is_user_banned(message.guild.id, message.author.id):
            await message.add_reaction(config.CROSS_EMOJI)
            await message.reply(
                f"{config.CROSS_EMOJI} **You are banned from registering for scrims in this server.**",
                delete_after=8,
            )
            return

        # Check mentions
        required_mentions = scrim["required_mentions"]
        valid_mentions = [m for m in message.mentions if not m.bot]

        # Anti-bot mentions check
        if any(m.bot for m in message.mentions):
            await message.add_reaction(config.CROSS_EMOJI)
            await message.reply(
                f"{config.CROSS_EMOJI} **Bot mentions are not allowed in registration.**",
                delete_after=7,
            )
            return

        if len(valid_mentions) < required_mentions:
            await message.add_reaction(config.CROSS_EMOJI)
            await message.reply(
                f"{config.CROSS_EMOJI} **Invalid Format! You must mention at least {required_mentions} teammates.**",
                delete_after=8,
            )
            return

        async with self._reg_lock:
            # Re-fetch latest scrim state
            scrim = await self.bot.db.get_scrim_by_id(scrim["id"])
            if not scrim or not scrim["is_open"]:
                await message.add_reaction(config.CROSS_EMOJI)
                return

            available_slots: List[int] = scrim["available_slots"]
            if not available_slots:
                await message.add_reaction(config.CROSS_EMOJI)
                await message.reply(
                    f"{config.CROSS_EMOJI} **All slots are full!**", delete_after=7
                )
                await self.close_scrim_internal(scrim, reason="Slots Full")
                return

            # Check if user already registered (anti-multi-registration)
            existing_user_slot = await self.bot.db.get_user_slot(
                scrim["id"], message.author.id
            )
            if existing_user_slot:
                await message.add_reaction(config.CROSS_EMOJI)
                await message.reply(
                    f"{config.CROSS_EMOJI} **You have already registered for Slot {existing_user_slot['slot_num']}!**",
                    delete_after=8,
                )
                return

            team_name = extract_team_name(message)

            # Check duplicate team name
            if scrim["no_duplicate_name"]:
                assigned_slots = await self.bot.db.get_assigned_slots(scrim["id"])
                if any(
                    s["team_name"].lower() == team_name.lower() for s in assigned_slots
                ):
                    await message.add_reaction(config.CROSS_EMOJI)
                    await message.reply(
                        f"{config.CROSS_EMOJI} **A team named '{team_name}' has already registered!**",
                        delete_after=8,
                    )
                    return

            # Assign next slot
            slot_num = available_slots.pop(0)
            member_ids = [m.id for m in valid_mentions]
            if message.author.id not in member_ids:
                member_ids.append(message.author.id)

            await self.bot.db.assign_slot(
                scrim_id=scrim["id"],
                slot_num=slot_num,
                user_id=message.author.id,
                team_name=team_name,
                message_id=message.id,
                members=member_ids,
            )

            # Update available slots in DB
            await self.bot.db.update_scrim(scrim["id"], available_slots=available_slots)

            # Assign Scrim Role
            role = message.guild.get_role(scrim["role_id"])
            if role:
                try:
                    await message.author.add_roles(
                        role, reason=f"Registered for {scrim['name']} Slot {slot_num}"
                    )
                except discord.Forbidden:
                    logger.warning(
                        f"Cannot assign role {role.name} to {message.author}"
                    )

            # React with success emoji
            await message.add_reaction(config.CHECK_EMOJI)

            # Send ephemeral/quick confirmation in logs or reply
            logger.info(
                f"{message.author} secured Slot {slot_num} ({team_name}) in {scrim['name']}"
            )

            # Update slotlist
            await self.refresh_slotlist(scrim)

            # If all slots filled, close scrim
            if not available_slots:
                await self.close_scrim_internal(scrim, reason="Slots Full")

    async def open_scrim_internal(self, scrim: Dict) -> bool:
        """Internal helper to unlock channel, ping role and open registration."""
        guild = self.bot.get_guild(scrim["guild_id"])
        if not guild:
            return False

        reg_channel = guild.get_channel(scrim["reg_channel_id"])
        if not reg_channel:
            return False

        # Unlock channel
        try:
            overwrites = reg_channel.overwrites_for(guild.default_role)
            overwrites.send_messages = True
            await reg_channel.set_permissions(
                guild.default_role,
                overwrite=overwrites,
                reason="Scrim registration opened",
            )
        except discord.Forbidden:
            return False

        await self.bot.db.update_scrim(scrim["id"], is_open=1)
        scrim["is_open"] = 1
        await self.refresh_slotlist(scrim)

        ping_role_text = ""
        if scrim["ping_role_id"]:
            ping_role = guild.get_role(scrim["ping_role_id"])
            if ping_role:
                ping_role_text = f"\n{ping_role.mention}"

        match_info = f" | **Match Time:** {scrim['match_time']}" if scrim.get("match_time") else ""
        open_embed = discord.Embed(
            title="🟢 Registration Started!",
            description=(
                f"**{scrim['name']}** registration is now **OPEN**!{match_info}\n\n"
                f"📌 **Format Requirements:**\n"
                f"• Team Name\n"
                f"• Minimum {scrim['required_mentions']} player mentions\n"
                f"• No duplicate team names or multi-registrations\n\n"
                f"Slots: **{len(scrim['available_slots'])}** remaining!"
            ),
            color=discord.Color.green(),
        )
        await reg_channel.send(content=ping_role_text or None, embed=open_embed)
        return True

    async def clean_scrim_internal(self, scrim: Dict):
        """Internal helper to reset slots, remove roles, and purge registration channel."""
        guild = self.bot.get_guild(scrim["guild_id"])
        if guild:
            role = guild.get_role(scrim["role_id"])
            if role:
                assigned = await self.bot.db.get_assigned_slots(scrim["id"])
                for slot in assigned:
                    member = guild.get_member(slot["user_id"])
                    if member and role in member.roles:
                        try:
                            await member.remove_roles(role, reason="Scrim auto-clean")
                        except discord.Forbidden:
                            pass

        await self.bot.db.clear_scrim_slots(scrim["id"])
        await self.bot.db.update_scrim(scrim["id"], is_open=0)

        if guild:
            reg_channel = guild.get_channel(scrim["reg_channel_id"])
            if reg_channel:
                try:
                    await reg_channel.purge(limit=100, check=lambda m: not m.pinned)
                except Exception as e:
                    logger.error(f"Failed to purge channel: {e}")

        updated = await self.bot.db.get_scrim_by_id(scrim["id"])
        if updated:
            await self.refresh_slotlist(updated)

    async def close_scrim_internal(self, scrim: Dict, reason: str = "Closed"):
        """Internal helper to close scrim and lock channel."""
        scrim_id = scrim["id"]
        await self.bot.db.update_scrim(scrim_id, is_open=0)

        reg_channel = self.bot.get_channel(scrim["reg_channel_id"])
        if reg_channel:
            try:
                # Lock send_messages for default role
                overwrites = reg_channel.overwrites_for(reg_channel.guild.default_role)
                overwrites.send_messages = False
                await reg_channel.set_permissions(
                    reg_channel.guild.default_role,
                    overwrite=overwrites,
                    reason=f"Scrim closed: {reason}",
                )

                close_embed = discord.Embed(
                    title="🔒 Registration Closed!",
                    description=f"**{scrim['name']}** registration is now **CLOSED**.\nReason: **{reason}**\nCheck slotlist in <#{scrim['slotlist_channel_id']}>.",
                    color=discord.Color.red(),
                )
                await reg_channel.send(embed=close_embed)
            except discord.Forbidden:
                pass

        # Update slotlist
        scrim["is_open"] = 0
        await self.refresh_slotlist(scrim)

    # ==================== Slash & Prefix Commands ====================

    @commands.hybrid_group(name="scrim", fallback="help")
    async def scrim_group(self, ctx: Context):
        """Commands for managing scrims."""
        embed = ctx.embed(
            title="🎮 Scrims Management Commands",
            description=(
                "`/scrim setup` - Setup a new scrim (with optional daily match_time)\n"
                "`/scrim time` - Schedule daily auto-open (1 hr before) & auto-close\n"
                "`/scrim autoclean` - Toggle daily auto-clean before opening\n"
                "`/scrim open` - Open registration and unlock channel\n"
                "`/scrim close` - Close registration and lock channel\n"
                "`/scrim slotlist` - Generate or refresh slotlist\n"
                "`/scrim clean` - Reset slots, purge channel and remove roles\n"
                "`/scrim reserve` - Reserve a slot for an invited team\n"
                "`/scrim list` - List all configured scrims in this server\n"
                "`/scrim delete` - Delete a scrim setup\n"
            ),
        )
        await ctx.send(embed=embed)

    @scrim_group.command(name="setup")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        name="Name of the scrim (e.g. 3PM Scrims or 9PM Scrims)",
        reg_channel="Channel where teams will send registration format",
        slotlist_channel="Channel where the slotlist embed will be posted",
        role="Role given to registered teams",
        match_time="Daily match time (e.g. '3:00 PM' or '9:00 PM') — auto-opens 1 hr before!",
        total_slots="Total number of slots (default 20)",
        start_slot="Starting slot number (default 1)",
        required_mentions="Minimum player mentions required (default 4)",
        ping_role="Role to ping when registration opens (optional)",
    )
    async def scrim_setup(
        self,
        ctx: Context,
        name: str,
        reg_channel: discord.TextChannel,
        slotlist_channel: discord.TextChannel,
        role: discord.Role,
        match_time: Optional[str] = None,
        total_slots: int = 20,
        start_slot: int = 1,
        required_mentions: int = 4,
        ping_role: Optional[discord.Role] = None,
    ):
        """Set up a new scrim registration (supports daily match_time auto-open 1 hr before)."""
        await ctx.defer()

        open_hm = None
        close_hm = None
        match_hm = None
        if match_time:
            sched = calculate_schedule_from_match(match_time, open_before_minutes=60)
            if not sched:
                return await ctx.error(
                    "Invalid `match_time` format! Examples: `3:00 PM`, `9:00 PM`, `15:00`, `21:00`."
                )
            open_hm, close_hm, match_hm = sched

        # Prevent duplicate scrim with the same open_time on the same channel
        guild_scrims = await self.bot.db.get_guild_scrims(ctx.guild.id)
        for existing in guild_scrims:
            if existing["reg_channel_id"] == reg_channel.id:
                if not match_time and not existing.get("open_time"):
                    return await ctx.error(
                        f"{reg_channel.mention} already has an unscheduled scrim **{existing['name']}** (ID: {existing['id']}). Provide `match_time` (e.g. `3:00 PM`) to schedule multiple daily scrims in one channel!"
                    )
                if open_hm and existing.get("open_time") == open_hm:
                    return await ctx.error(
                        f"{reg_channel.mention} already has **{existing['name']}** (ID: {existing['id']}) opening at `{open_hm}`."
                    )

        scrim_id = await self.bot.db.create_scrim(
            guild_id=ctx.guild.id,
            name=name,
            reg_channel_id=reg_channel.id,
            slotlist_channel_id=slotlist_channel.id,
            role_id=role.id,
            total_slots=total_slots,
            start_slot=start_slot,
            required_mentions=required_mentions,
            ping_role_id=ping_role.id if ping_role else None,
            open_time=open_hm,
            close_time=close_hm,
            match_time=match_hm,
        )

        scrim = await self.bot.db.get_scrim_by_id(scrim_id)

        # Post initial slotlist message
        slotlist_embed = await self.build_slotlist_embed(scrim)
        slotlist_msg = await slotlist_channel.send(embed=slotlist_embed)
        await self.bot.db.update_scrim(scrim_id, slotlist_message_id=slotlist_msg.id)

        schedule_line = (
            f"**Daily Schedule ({config.TIMEZONE}):**\n"
            f"• Match Time: `{match_hm}`\n"
            f"• Auto-Opens (1 hr before): `{open_hm}`\n"
            f"• Auto-Closes: `{close_hm}` (or when slots full)\n"
            f"• Auto-Clean before open: `ON`\n\n"
            if match_hm
            else f"Use `/scrim open {scrim_id}` to start registration, or `/scrim time {scrim_id} 3:00 PM` to schedule daily!\n\n"
        )

        embed = ctx.embed(
            title="✅ Scrim Setup Complete!",
            description=(
                f"**Scrim ID:** `{scrim_id}`\n"
                f"**Name:** {name}\n"
                f"**Registration Channel:** {reg_channel.mention}\n"
                f"**Slotlist Channel:** {slotlist_channel.mention}\n"
                f"**Role:** {role.mention}\n"
                f"**Slots:** {total_slots} (Slots {start_slot} to {start_slot + total_slots - 1})\n"
                f"**Required Mentions:** {required_mentions}\n"
                f"**Ping Role:** {ping_role.mention if ping_role else 'None'}\n\n"
                + schedule_line
            ),
        )
        await ctx.send(embed=embed)

    @scrim_group.command(name="open")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(scrim_id="ID of the scrim to open (optional if in reg channel)")
    async def scrim_open(self, ctx: Context, scrim_id: Optional[int] = None):
        """Open registration and unlock the channel immediately."""
        await ctx.defer()
        if scrim_id:
            scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        else:
            scrim = await self.bot.db.get_scrim_by_reg_channel(ctx.channel.id)

        if not scrim:
            return await ctx.error(
                "Scrim not found. Please provide a valid Scrim ID or run inside the registration channel."
            )

        success = await self.open_scrim_internal(scrim)
        if success:
            await ctx.success(f"Successfully opened **{scrim['name']}**!")
        else:
            await ctx.error("Failed to open scrim. Please check bot permissions in the registration channel.")

    @scrim_group.command(name="time")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        scrim_id="ID of the scrim",
        match_time="Daily match time (e.g. '3:00 PM' or '9:00 PM', or 'off' to disable)",
        open_before_minutes="Minutes before match time to open registration (default 60 = 1 hour)",
    )
    async def scrim_time(
        self,
        ctx: Context,
        scrim_id: int,
        match_time: str,
        open_before_minutes: int = 60,
    ):
        """Schedule daily auto-open (1 hr before match) & auto-close (at match time)."""
        await ctx.defer()
        scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        if not scrim:
            return await ctx.error("Scrim not found.")

        if match_time.lower() in ("off", "none", "remove", "disable"):
            await self.bot.db.update_scrim(
                scrim_id, open_time=None, close_time=None, match_time=None
            )
            return await ctx.success(
                f"Disabled automated daily schedule for **{scrim['name']}**."
            )

        open_before_minutes = max(5, min(open_before_minutes, 360))
        sched = calculate_schedule_from_match(match_time, open_before_minutes)
        if not sched:
            return await ctx.error(
                "Invalid time format! Examples: `3:00 PM`, `9:00 PM`, `15:00`, `21:00`."
            )

        open_hm, close_hm, match_hm = sched
        await self.bot.db.update_scrim(
            scrim_id, open_time=open_hm, close_time=close_hm, match_time=match_hm
        )
        await ctx.success(
            f"⏰ **Daily Schedule Set for {scrim['name']}!**\n"
            f"• **Match Time:** `{match_hm}`\n"
            f"• **Auto-Open ({open_before_minutes} min before):** `{open_hm}`\n"
            f"• **Auto-Close:** `{close_hm}` (or earlier if slots full)\n"
            f"• **Timezone:** `{config.TIMEZONE}`"
        )

    @scrim_group.command(name="autoclean")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        scrim_id="ID of the scrim",
        enabled="True to auto-clean yesterday's slots/roles before opening daily, False to disable",
    )
    async def scrim_autoclean(self, ctx: Context, scrim_id: int, enabled: bool):
        """Enable or disable automatic daily cleanup before registration opens."""
        await ctx.defer()
        scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        if not scrim:
            return await ctx.error("Scrim not found.")

        await self.bot.db.update_scrim(scrim_id, auto_clean=1 if enabled else 0)
        status = "ON" if enabled else "OFF"
        await ctx.success(
            f"Auto-Clean before daily open for **{scrim['name']}** is now **{status}**."
        )

    @scrim_group.command(name="close")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(scrim_id="ID of the scrim to close (optional if in reg channel)")
    async def scrim_close(self, ctx: Context, scrim_id: Optional[int] = None):
        """Close registration and lock the channel."""
        await ctx.defer()
        if scrim_id:
            scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        else:
            scrim = await self.bot.db.get_scrim_by_reg_channel(ctx.channel.id)

        if not scrim:
            return await ctx.error("Scrim not found.")

        await self.close_scrim_internal(scrim, reason=f"Closed by {ctx.author}")
        await ctx.success(f"Closed registration for **{scrim['name']}**.")

    @scrim_group.command(name="slotlist")
    @app_commands.describe(scrim_id="ID of the scrim")
    async def scrim_slotlist(self, ctx: Context, scrim_id: Optional[int] = None):
        """View or refresh the slotlist."""
        await ctx.defer()
        if scrim_id:
            scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        else:
            scrim = await self.bot.db.get_scrim_by_reg_channel(ctx.channel.id)

        if not scrim:
            return await ctx.error("Scrim not found.")

        embed = await self.build_slotlist_embed(scrim)
        await ctx.send(embed=embed)

    @scrim_group.command(name="clean")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(scrim_id="ID of the scrim to clean")
    async def scrim_clean(self, ctx: Context, scrim_id: Optional[int] = None):
        """Reset scrim slots, remove roles, and purge registration channel."""
        await ctx.defer()
        if scrim_id:
            scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        else:
            scrim = await self.bot.db.get_scrim_by_reg_channel(ctx.channel.id)

        if not scrim:
            return await ctx.error("Scrim not found.")

        await self.clean_scrim_internal(scrim)

        await ctx.success(
            f"Successfully cleaned **{scrim['name']}**! Slots reset and registration closed."
        )

    @scrim_group.command(name="reserve")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(
        scrim_id="ID of the scrim",
        slot_num="Slot number to reserve",
        team_name="Name of the team",
    )
    async def scrim_reserve(
        self, ctx: Context, scrim_id: int, slot_num: int, team_name: str
    ):
        """Reserve a slot for an invited team."""
        await ctx.defer()
        scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        if not scrim:
            return await ctx.error("Scrim not found.")

        available = scrim["available_slots"]
        if slot_num not in available:
            return await ctx.error(
                f"Slot {slot_num} is not available (already assigned or reserved)."
            )

        available.remove(slot_num)
        await self.bot.db.update_scrim(scrim_id, available_slots=available)
        await self.bot.db.add_reserved_slot(
            scrim_id=scrim_id, slot_num=slot_num, team_name=team_name
        )

        scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        await self.refresh_slotlist(scrim)
        await ctx.success(f"Reserved **Slot {slot_num}** for **{team_name}**!")

    @scrim_group.command(name="list")
    async def scrim_list(self, ctx: Context):
        """List all scrims in this server."""
        await ctx.defer()
        scrims = await self.bot.db.get_guild_scrims(ctx.guild.id)
        if not scrims:
            return await ctx.info(
                "No scrims configured yet. Use `/scrim setup` to create one!"
            )

        embed = ctx.embed(title=f"📋 Scrims in {ctx.guild.name}")
        for s in scrims:
            status = "🟢 Open" if s["is_open"] else "🔴 Closed"
            sched_str = (
                f"Match `{s.get('match_time') or '-'}` | Open `{s['open_time']}` | Close `{s.get('close_time') or '-'}`"
                if s.get("open_time")
                else "Manual (No schedule)"
            )
            embed.add_field(
                name=f"{s['name']} (ID: {s['id']})",
                value=(
                    f"**Status:** {status}\n"
                    f"**Schedule:** {sched_str}\n"
                    f"**Auto-Clean:** {'ON' if s.get('auto_clean', 1) else 'OFF'}\n"
                    f"**Reg Channel:** <#{s['reg_channel_id']}>\n"
                    f"**Slotlist:** <#{s['slotlist_channel_id']}>\n"
                    f"**Slots:** {len(s['available_slots'])}/{s['total_slots']} free"
                ),
                inline=False,
            )
        await ctx.send(embed=embed)

    @scrim_group.command(name="delete")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(scrim_id="ID of the scrim to delete")
    async def scrim_delete(self, ctx: Context, scrim_id: int):
        """Delete a scrim setup."""
        await ctx.defer()
        scrim = await self.bot.db.get_scrim_by_id(scrim_id)
        if not scrim:
            return await ctx.error("Scrim not found.")

        await self.bot.db.delete_scrim(scrim_id)
        await ctx.success(f"Deleted scrim **{scrim['name']}** (ID: {scrim_id}).")


async def setup(bot):
    await bot.add_cog(Scrims(bot))

