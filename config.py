import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

if ENV_PATH.exists():
    load_dotenv(ENV_PATH)
else:
    load_dotenv()

# Bot credentials & basic settings
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
PREFIX = os.getenv("PREFIX", "!")
EMBED_COLOR = int(os.getenv("EMBED_COLOR", "0x00FFB3"), 16)
FOOTER_TEXT = os.getenv("FOOTER_TEXT", "ApexReg Esports Management")

# Paths
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
FONTS_DIR = DATA_DIR / "fonts"
DB_PATH = BASE_DIR / os.getenv("DATABASE_PATH", "data/regbot.db")

# Default Scrim Settings
DEFAULT_REQUIRED_MENTIONS = 4
DEFAULT_TOTAL_SLOTS = 20
DEFAULT_START_SLOT = 1
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")

# Emojis
CHECK_EMOJI = "✅"
CROSS_EMOJI = "❌"
WARN_EMOJI = "⚠️"
SLOT_EMOJI = "🎟️"

