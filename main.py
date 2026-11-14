import asyncio
import logging
import sys
from pathlib import Path
import config
from core.bot import ApexBot

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)-8s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.DATA_DIR / "bot.log", encoding="utf-8"),
    ],
)

logger = logging.getLogger("ApexReg.Main")


def main():
    token = config.DISCORD_TOKEN
    if not token or token == "your_bot_token_here":
        logger.error(
            "\n"
            + "=" * 60
            + "\n[!] BOT TOKEN MISSING!\n"
            + "Please open 'D:\\REGBOT\\MYOWN\\.env' and paste your Discord Bot Token:\n"
            + "DISCORD_TOKEN=your_bot_token_here\n"
            + "Get your token at: https://discord.com/developers/applications\n"
            + "=" * 60
        )
        sys.exit(1)

    bot = ApexBot()

    try:
        bot.run(token)
    except KeyboardInterrupt:
        logger.info("Bot process interrupted by user. Exiting...")
    except Exception as e:
        logger.error(f"Fatal error during bot execution: {e}", exc_info=True)


if __name__ == "__main__":
    main()

