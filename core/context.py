import discord
from discord.ext import commands
from typing import Optional, Any
import config


class Context(commands.Context):
    def embed(
        self,
        title: Optional[str] = None,
        description: Optional[str] = None,
        color: Optional[int] = None,
        **kwargs: Any,
    ) -> discord.Embed:
        """Create a standardized embed with guild color and footer."""
        if color is None:
            color = getattr(self.bot, "color", config.EMBED_COLOR)

        e = discord.Embed(title=title, description=description, color=color, **kwargs)
        footer_text = getattr(self.bot, "footer", config.FOOTER_TEXT)
        e.set_footer(
            text=footer_text,
            icon_url=self.bot.user.display_avatar.url if self.bot.user else None,
        )
        return e

    async def success(self, description: str, **kwargs) -> discord.Message:
        """Send a success embed."""
        embed = discord.Embed(
            title=f"{config.CHECK_EMOJI} Success",
            description=description,
            color=discord.Color.green(),
        )
        return await self.send(embed=embed, **kwargs)

    async def error(self, description: str, **kwargs) -> discord.Message:
        """Send an error embed."""
        embed = discord.Embed(
            title=f"{config.CROSS_EMOJI} Error",
            description=description,
            color=discord.Color.red(),
        )
        return await self.send(embed=embed, **kwargs)

    async def warn(self, description: str, **kwargs) -> discord.Message:
        """Send a warning embed."""
        embed = discord.Embed(
            title=f"{config.WARN_EMOJI} Warning",
            description=description,
            color=discord.Color.gold(),
        )
        return await self.send(embed=embed, **kwargs)

    async def info(self, description: str, **kwargs) -> discord.Message:
        """Send an info embed."""
        embed = self.embed(description=description)
        return await self.send(embed=embed, **kwargs)

