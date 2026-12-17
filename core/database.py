import json
import logging
from typing import Any, Dict, List, Optional
import aiosqlite
import config

logger = logging.getLogger("ApexReg.Database")


class Database:
    def __init__(self, db_path=config.DB_PATH):
        self.db_path = db_path
        self._conn: Optional[aiosqlite.Connection] = None

    async def connect(self):
        """Connect to SQLite and initialize schema."""
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._create_tables()
        logger.info(f"Connected to SQLite database at {self.db_path}")

    async def close(self):
        """Close database connection."""
        if self._conn:
            await self._conn.close()

    async def _create_tables(self):
        """Creates tables if they don't exist."""
        async with self._conn.cursor() as cur:
            # Guild settings
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS guild_settings (
                    guild_id INTEGER PRIMARY KEY,
                    prefix TEXT DEFAULT '!',
                    color INTEGER DEFAULT 65459,
                    footer TEXT DEFAULT 'ApexReg Esports',
                    mod_role_id INTEGER,
                    log_channel_id INTEGER
                );
                """
            )

            # Scrims
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS scrims (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    reg_channel_id INTEGER NOT NULL,
                    slotlist_channel_id INTEGER NOT NULL,
                    slotlist_message_id INTEGER,
                    role_id INTEGER NOT NULL,
                    required_mentions INTEGER DEFAULT 4,
                    start_slot INTEGER DEFAULT 1,
                    total_slots INTEGER DEFAULT 20,
                    available_slots TEXT NOT NULL,
                    is_open INTEGER DEFAULT 0,
                    auto_clean INTEGER DEFAULT 1,
                    teamname_compulsion INTEGER DEFAULT 1,
                    no_duplicate_name INTEGER DEFAULT 1,
                    ping_role_id INTEGER,
                    open_time TEXT,
                    close_time TEXT,
                    match_time TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

            # Assigned slots
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS assigned_slots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scrim_id INTEGER NOT NULL,
                    slot_num INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    team_name TEXT NOT NULL,
                    message_id INTEGER,
                    members TEXT,
                    registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (scrim_id) REFERENCES scrims(id) ON DELETE CASCADE
                );
                """
            )

            # Reserved slots
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS reserved_slots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scrim_id INTEGER NOT NULL,
                    slot_num INTEGER NOT NULL,
                    team_name TEXT NOT NULL,
                    user_id INTEGER,
                    FOREIGN KEY (scrim_id) REFERENCES scrims(id) ON DELETE CASCADE
                );
                """
            )

            # Banned teams / users
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS banned_teams (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    reason TEXT,
                    banned_by INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

            # Tagcheck channels
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS tagcheck_channels (
                    channel_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    required_mentions INTEGER DEFAULT 4,
                    delete_after INTEGER DEFAULT 10
                );
                """
            )

            # Slot Manager Messages
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS slot_managers (
                    message_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    scrim_id INTEGER NOT NULL
                );
                """
            )

            # Secret IDP Messages (only visible to registered players)
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS secret_idps (
                    message_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    scrim_id INTEGER NOT NULL,
                    room_id TEXT NOT NULL,
                    password TEXT NOT NULL,
                    map_name TEXT DEFAULT 'Classic',
                    match_time TEXT DEFAULT 'TBD'
                );
                """
            )

            # Tournaments
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS tournaments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    reg_channel_id INTEGER UNIQUE NOT NULL,
                    slotlist_channel_id INTEGER NOT NULL,
                    role_id INTEGER NOT NULL,
                    total_slots INTEGER DEFAULT 50,
                    required_mentions INTEGER DEFAULT 4,
                    is_open INTEGER DEFAULT 0
                );
                """
            )

            await self._conn.commit()
            await self._migrate_scrims_table()

    async def _migrate_scrims_table(self):
        """Ensure scrims table has match_time/close_time and allows multiple scrims per channel."""
        async with self._conn.execute("PRAGMA table_info(scrims)") as cur:
            cols = {row["name"] for row in await cur.fetchall()}

        if "close_time" not in cols:
            await self._conn.execute("ALTER TABLE scrims ADD COLUMN close_time TEXT")
        if "match_time" not in cols:
            await self._conn.execute("ALTER TABLE scrims ADD COLUMN match_time TEXT")

        async with self._conn.execute("PRAGMA index_list(scrims)") as cur:
            indexes = await cur.fetchall()

        has_unique_reg = False
        for idx in indexes:
            if idx["unique"]:
                async with self._conn.execute(f"PRAGMA index_info('{idx['name']}')") as icur:
                    idx_cols = [r["name"] for r in await icur.fetchall()]
                    if idx_cols == ["reg_channel_id"]:
                        has_unique_reg = True
                        break

        if has_unique_reg:
            await self._conn.execute("PRAGMA foreign_keys=OFF")
            await self._conn.execute(
                """
                CREATE TABLE scrims_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    reg_channel_id INTEGER NOT NULL,
                    slotlist_channel_id INTEGER NOT NULL,
                    slotlist_message_id INTEGER,
                    role_id INTEGER NOT NULL,
                    required_mentions INTEGER DEFAULT 4,
                    start_slot INTEGER DEFAULT 1,
                    total_slots INTEGER DEFAULT 20,
                    available_slots TEXT NOT NULL,
                    is_open INTEGER DEFAULT 0,
                    auto_clean INTEGER DEFAULT 1,
                    teamname_compulsion INTEGER DEFAULT 1,
                    no_duplicate_name INTEGER DEFAULT 1,
                    ping_role_id INTEGER,
                    open_time TEXT,
                    close_time TEXT,
                    match_time TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            await self._conn.execute(
                """
                INSERT INTO scrims_new (
                    id, guild_id, name, reg_channel_id, slotlist_channel_id,
                    slotlist_message_id, role_id, required_mentions, start_slot,
                    total_slots, available_slots, is_open, auto_clean,
                    teamname_compulsion, no_duplicate_name, ping_role_id,
                    open_time, close_time, match_time, created_at
                )
                SELECT
                    id, guild_id, name, reg_channel_id, slotlist_channel_id,
                    slotlist_message_id, role_id, required_mentions, start_slot,
                    total_slots, available_slots, is_open, auto_clean,
                    teamname_compulsion, no_duplicate_name, ping_role_id,
                    open_time, close_time, match_time, created_at
                FROM scrims;
                """
            )
            await self._conn.execute("DROP TABLE scrims")
            await self._conn.execute("ALTER TABLE scrims_new RENAME TO scrims")
            await self._conn.execute("PRAGMA foreign_keys=ON")

        await self._conn.commit()

    # ==================== Guild Settings ====================
    async def get_guild_settings(self, guild_id: int) -> Dict[str, Any]:
        async with self._conn.execute(
            "SELECT * FROM guild_settings WHERE guild_id = ?", (guild_id,)
        ) as cur:
            row = await cur.fetchone()
            if row:
                return dict(row)
            # Default insert
            await self._conn.execute(
                "INSERT OR IGNORE INTO guild_settings (guild_id, prefix, color, footer) VALUES (?, ?, ?, ?)",
                (guild_id, config.PREFIX, config.EMBED_COLOR, config.FOOTER_TEXT),
            )
            await self._conn.commit()
            return {
                "guild_id": guild_id,
                "prefix": config.PREFIX,
                "color": config.EMBED_COLOR,
                "footer": config.FOOTER_TEXT,
                "mod_role_id": None,
                "log_channel_id": None,
            }

    async def update_guild_settings(self, guild_id: int, **kwargs):
        fields = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [guild_id]
        await self._conn.execute(
            f"UPDATE guild_settings SET {fields} WHERE guild_id = ?", values
        )
        await self._conn.commit()

    # ==================== Scrims ====================
    async def create_scrim(
        self,
        guild_id: int,
        name: str,
        reg_channel_id: int,
        slotlist_channel_id: int,
        role_id: int,
        total_slots: int = 20,
        start_slot: int = 1,
        required_mentions: int = 4,
        ping_role_id: Optional[int] = None,
        open_time: Optional[str] = None,
        close_time: Optional[str] = None,
        match_time: Optional[str] = None,
    ) -> int:
        available_slots = json.dumps(list(range(start_slot, start_slot + total_slots)))
        async with self._conn.execute(
            """
            INSERT INTO scrims (
                guild_id, name, reg_channel_id, slotlist_channel_id, role_id,
                total_slots, start_slot, required_mentions, available_slots,
                ping_role_id, open_time, close_time, match_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                name,
                reg_channel_id,
                slotlist_channel_id,
                role_id,
                total_slots,
                start_slot,
                required_mentions,
                available_slots,
                ping_role_id,
                open_time,
                close_time,
                match_time,
            ),
        ) as cur:
            await self._conn.commit()
            return cur.lastrowid

    async def get_scrim_by_id(self, scrim_id: int) -> Optional[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM scrims WHERE id = ?", (scrim_id,)
        ) as cur:
            row = await cur.fetchone()
            if row:
                res = dict(row)
                res["available_slots"] = json.loads(res["available_slots"])
                return res
            return None

    async def get_scrim_by_reg_channel(
        self, reg_channel_id: int
    ) -> Optional[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM scrims WHERE reg_channel_id = ? ORDER BY is_open DESC, id ASC LIMIT 1",
            (reg_channel_id,),
        ) as cur:
            row = await cur.fetchone()
            if row:
                res = dict(row)
                res["available_slots"] = json.loads(res["available_slots"])
                return res
            return None

    async def get_guild_scrims(self, guild_id: int) -> List[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM scrims WHERE guild_id = ? ORDER BY id DESC", (guild_id,)
        ) as cur:
            rows = await cur.fetchall()
            results = []
            for row in rows:
                item = dict(row)
                item["available_slots"] = json.loads(item["available_slots"])
                results.append(item)
            return results

    async def get_all_scrims_with_open_time(self) -> List[Dict[str, Any]]:
        async with self._conn.execute(
            """
            SELECT * FROM scrims
            WHERE (open_time IS NOT NULL AND open_time != '')
               OR (close_time IS NOT NULL AND close_time != '')
            """
        ) as cur:
            rows = await cur.fetchall()
            results = []
            for row in rows:
                item = dict(row)
                item["available_slots"] = json.loads(item["available_slots"])
                results.append(item)
            return results

    async def update_scrim(self, scrim_id: int, **kwargs):
        if "available_slots" in kwargs and isinstance(kwargs["available_slots"], list):
            kwargs["available_slots"] = json.dumps(kwargs["available_slots"])
        fields = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [scrim_id]
        await self._conn.execute(f"UPDATE scrims SET {fields} WHERE id = ?", values)
        await self._conn.commit()

    async def delete_scrim(self, scrim_id: int):
        await self._conn.execute("DELETE FROM scrims WHERE id = ?", (scrim_id,))
        await self._conn.execute(
            "DELETE FROM assigned_slots WHERE scrim_id = ?", (scrim_id,)
        )
        await self._conn.execute(
            "DELETE FROM reserved_slots WHERE scrim_id = ?", (scrim_id,)
        )
        await self._conn.commit()

    # ==================== Assigned Slots ====================
    async def assign_slot(
        self,
        scrim_id: int,
        slot_num: int,
        user_id: int,
        team_name: str,
        message_id: Optional[int] = None,
        members: Optional[List[int]] = None,
    ) -> int:
        members_str = json.dumps(members or [user_id])
        async with self._conn.execute(
            """
            INSERT INTO assigned_slots (scrim_id, slot_num, user_id, team_name, message_id, members)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (scrim_id, slot_num, user_id, team_name, message_id, members_str),
        ) as cur:
            await self._conn.commit()
            return cur.lastrowid

    async def get_assigned_slots(self, scrim_id: int) -> List[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM assigned_slots WHERE scrim_id = ? ORDER BY slot_num ASC",
            (scrim_id,),
        ) as cur:
            rows = await cur.fetchall()
            results = []
            for row in rows:
                item = dict(row)
                item["members"] = json.loads(item["members"] or "[]")
                results.append(item)
            return results

    async def get_user_slot(
        self, scrim_id: int, user_id: int
    ) -> Optional[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM assigned_slots WHERE scrim_id = ? AND user_id = ?",
            (scrim_id, user_id),
        ) as cur:
            row = await cur.fetchone()
            if row:
                res = dict(row)
                res["members"] = json.loads(res["members"] or "[]")
                return res
            return None

    async def remove_assigned_slot(self, scrim_id: int, slot_num: int):
        await self._conn.execute(
            "DELETE FROM assigned_slots WHERE scrim_id = ? AND slot_num = ?",
            (scrim_id, slot_num),
        )
        await self._conn.commit()

    async def clear_scrim_slots(self, scrim_id: int):
        scrim = await self.get_scrim_by_id(scrim_id)
        if not scrim:
            return
        await self._conn.execute(
            "DELETE FROM assigned_slots WHERE scrim_id = ?", (scrim_id,)
        )
        reserved = await self.get_reserved_slots(scrim_id)
        reserved_nums = {r["slot_num"] for r in reserved}
        full_slots = [
            s
            for s in range(scrim["start_slot"], scrim["start_slot"] + scrim["total_slots"])
            if s not in reserved_nums
        ]
        await self.update_scrim(scrim_id, available_slots=full_slots)

    # ==================== Reserved Slots ====================
    async def add_reserved_slot(
        self,
        scrim_id: int,
        slot_num: int,
        team_name: str,
        user_id: Optional[int] = None,
    ):
        await self._conn.execute(
            "INSERT INTO reserved_slots (scrim_id, slot_num, team_name, user_id) VALUES (?, ?, ?, ?)",
            (scrim_id, slot_num, team_name, user_id),
        )
        await self._conn.commit()

    async def get_reserved_slots(self, scrim_id: int) -> List[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM reserved_slots WHERE scrim_id = ?", (scrim_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    async def delete_reserved_slot(self, scrim_id: int, slot_num: int):
        await self._conn.execute(
            "DELETE FROM reserved_slots WHERE scrim_id = ? AND slot_num = ?",
            (scrim_id, slot_num),
        )
        await self._conn.commit()

    # ==================== Banned Teams ====================
    async def is_user_banned(self, guild_id: int, user_id: int) -> bool:
        async with self._conn.execute(
            "SELECT id FROM banned_teams WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ) as cur:
            return (await cur.fetchone()) is not None

    async def ban_user(
        self,
        guild_id: int,
        user_id: int,
        reason: Optional[str] = None,
        banned_by: Optional[int] = None,
    ):
        await self._conn.execute(
            "INSERT INTO banned_teams (guild_id, user_id, reason, banned_by) VALUES (?, ?, ?, ?)",
            (guild_id, user_id, reason, banned_by),
        )
        await self._conn.commit()

    async def unban_user(self, guild_id: int, user_id: int) -> bool:
        async with self._conn.execute(
            "DELETE FROM banned_teams WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ) as cur:
            await self._conn.commit()
            return cur.rowcount > 0

    async def get_banned_users(self, guild_id: int) -> List[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM banned_teams WHERE guild_id = ? ORDER BY id DESC",
            (guild_id,),
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    # ==================== Tagcheck Channels ====================
    async def set_tagcheck_channel(
        self,
        channel_id: int,
        guild_id: int,
        required_mentions: int = 4,
        delete_after: int = 10,
    ):
        await self._conn.execute(
            """
            INSERT OR REPLACE INTO tagcheck_channels (channel_id, guild_id, required_mentions, delete_after)
            VALUES (?, ?, ?, ?)
            """,
            (channel_id, guild_id, required_mentions, delete_after),
        )
        await self._conn.commit()

    async def get_tagcheck_channel(self, channel_id: int) -> Optional[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM tagcheck_channels WHERE channel_id = ?", (channel_id,)
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def remove_tagcheck_channel(self, channel_id: int) -> bool:
        async with self._conn.execute(
            "DELETE FROM tagcheck_channels WHERE channel_id = ?", (channel_id,)
        ) as cur:
            await self._conn.commit()
            return cur.rowcount > 0

    # ==================== Slot Managers ====================
    async def save_slot_manager(
        self, message_id: int, guild_id: int, channel_id: int, scrim_id: int
    ):
        await self._conn.execute(
            "INSERT OR REPLACE INTO slot_managers (message_id, guild_id, channel_id, scrim_id) VALUES (?, ?, ?, ?)",
            (message_id, guild_id, channel_id, scrim_id),
        )
        await self._conn.commit()

    async def get_all_slot_managers(self) -> List[Dict[str, Any]]:
        async with self._conn.execute("SELECT * FROM slot_managers") as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    # ==================== Secret IDPs ====================
    async def save_secret_idp(
        self,
        message_id: int,
        guild_id: int,
        scrim_id: int,
        room_id: str,
        password: str,
        map_name: str = "Classic",
        match_time: str = "TBD",
    ):
        await self._conn.execute(
            """
            INSERT OR REPLACE INTO secret_idps (message_id, guild_id, scrim_id, room_id, password, map_name, match_time)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (message_id, guild_id, scrim_id, room_id, password, map_name, match_time),
        )
        await self._conn.commit()

    async def get_secret_idp(self, message_id: int) -> Optional[Dict[str, Any]]:
        async with self._conn.execute(
            "SELECT * FROM secret_idps WHERE message_id = ?", (message_id,)
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_registered_slot_for_member(
        self, scrim_id: int, user_id: int
    ) -> Optional[Dict[str, Any]]:
        """Returns the slot if user_id is the team leader OR one of the mentioned teammates."""
        slots = await self.get_assigned_slots(scrim_id)
        for slot in slots:
            if slot["user_id"] == user_id or user_id in slot.get("members", []):
                return slot
        return None

