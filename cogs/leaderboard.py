import io
import logging
import re
from typing import Dict, List, Optional, Tuple
import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont
import config
from core.context import Context

logger = logging.getLogger("ApexReg.Leaderboard")

# Standard 10-Point Scoring Matrix (BGIS / PMGC / Modern Esports standard)
STANDARD_PLACE_POINTS = {
    1: 10,
    2: 6,
    3: 5,
    4: 4,
    5: 3,
    6: 2,
    7: 1,
    8: 1,
}

# Classic 15-Point Matrix
CLASSIC_PLACE_POINTS = {
    1: 15,
    2: 12,
    3: 10,
    4: 8,
    5: 6,
    6: 4,
    7: 2,
    8: 1,
    9: 1,
    10: 1,
    11: 1,
    12: 1,
}


def parse_match_data(text: str, point_system: str = "10") -> List[Dict]:
    """
    Parses lines in formats like:
    1. Team Soul - 10 kills
    2. GodLike - 8
    Team X : 5 kills
    """
    matrix = STANDARD_PLACE_POINTS if point_system == "10" else CLASSIC_PLACE_POINTS
    teams = []

    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    rank_counter = 1

    for line in lines:
        # Match "1. Team Name - 5 kills" or "Team Name - 5" or "Team Name, 5"
        match = re.search(
            r"^(?:(\d+)[\.\)\-\:\s]+)?([A-Za-z0-9\s\_\.\-]+?)(?:[\:\-\,\=]\s*|\s+)(\d+)(?:\s*kills?)?$",
            line,
            re.IGNORECASE,
        )
        if match:
            given_rank = match.group(1)
            raw_team = match.group(2).strip()
            kills = int(match.group(3))

            rank = int(given_rank) if given_rank else rank_counter
            place_pts = matrix.get(rank, 0)
            total_pts = place_pts + kills

            teams.append(
                {
                    "rank": rank,
                    "team": raw_team,
                    "place_pts": place_pts,
                    "kills": kills,
                    "total_pts": total_pts,
                }
            )
            rank_counter += 1

    # Sort primarily by total points, tie-break with kills, then place points
    teams.sort(key=lambda t: (t["total_pts"], t["kills"], t["place_pts"]), reverse=True)

    # Re-assign final standings rank
    for idx, t in enumerate(teams, start=1):
        t["standing_rank"] = idx

    return teams


def generate_leaderboard_image(
    title: str, teams: List[Dict], subtitle: str = "Overall Standings"
) -> io.BytesIO:
    """Renders a sleek, modern dark-themed esports points table image using PIL."""
    row_height = 48
    header_height = 140
    total_height = max(header_height + (len(teams) * row_height) + 50, 450)
    width = 950

    # Create dark gradient background
    img = Image.new("RGBA", (width, total_height), color=(18, 20, 26, 255))
    draw = ImageDraw.Draw(img)

    # Font setup
    font_path_bold = config.FONTS_DIR / "robo-bold.ttf"
    font_path_regular = config.FONTS_DIR / "Ubuntu-Regular.ttf"

    try:
        title_font = ImageFont.truetype(str(font_path_bold), 42)
        sub_font = ImageFont.truetype(str(font_path_regular), 20)
        table_hdr_font = ImageFont.truetype(str(font_path_bold), 22)
        row_font = ImageFont.truetype(str(font_path_bold), 20)
    except Exception:
        title_font = ImageFont.load_default()
        sub_font = ImageFont.load_default()
        table_hdr_font = ImageFont.load_default()
        row_font = ImageFont.load_default()

    # Draw Header Banner
    draw.rectangle([(0, 0), (width, 100)], fill=(28, 32, 43))
    # Accent top border
    draw.rectangle([(0, 0), (width, 5)], fill=(0, 255, 179))

    draw.text((35, 20), title.upper(), fill=(255, 255, 255), font=title_font)
    draw.text((35, 68), subtitle, fill=(0, 255, 179), font=sub_font)

    # Table Column Headers
    header_y = 110
    draw.rectangle([(20, header_y), (width - 20, header_y + 36)], fill=(38, 43, 58))

    col_rank = 40
    col_team = 130
    col_place = 520
    col_kills = 660
    col_total = 800

    draw.text((col_rank, header_y + 6), "#", fill=(170, 180, 200), font=table_hdr_font)
    draw.text((col_team, header_y + 6), "TEAM NAME", fill=(170, 180, 200), font=table_hdr_font)
    draw.text((col_place, header_y + 6), "PLACE", fill=(170, 180, 200), font=table_hdr_font)
    draw.text((col_kills, header_y + 6), "KILLS", fill=(170, 180, 200), font=table_hdr_font)
    draw.text((col_total, header_y + 6), "TOTAL", fill=(0, 255, 179), font=table_hdr_font)

    # Render Team Rows
    current_y = header_y + 44
    for t in teams:
        rank = t["standing_rank"]
        # Alternate row backgrounds
        row_bg = (24, 27, 36) if rank % 2 == 0 else (30, 34, 46)

        # Highlight top 3 teams
        if rank == 1:
            row_bg = (45, 52, 65)
        elif rank == 2:
            row_bg = (38, 45, 56)
        elif rank == 3:
            row_bg = (34, 40, 50)

        draw.rectangle([(20, current_y), (width - 20, current_y + 42)], fill=row_bg)

        # Rank badge
        rank_color = (255, 215, 0) if rank == 1 else (192, 192, 192) if rank == 2 else (205, 127, 50) if rank == 3 else (255, 255, 255)
        draw.text((col_rank, current_y + 8), f"{rank:02d}", fill=rank_color, font=row_font)

        # Team name
        draw.text((col_team, current_y + 8), t["team"][:26], fill=(255, 255, 255), font=row_font)

        # Placement, Kills, Total
        draw.text((col_place + 15, current_y + 8), str(t["place_pts"]), fill=(200, 210, 225), font=row_font)
        draw.text((col_kills + 15, current_y + 8), str(t["kills"]), fill=(200, 210, 225), font=row_font)
        draw.text((col_total + 15, current_y + 8), str(t["total_pts"]), fill=(0, 255, 179), font=row_font)

        current_y += 46

    # Bottom watermark
    draw.text((width - 250, total_height - 30), "ApexReg Esports Manager", fill=(90, 100, 120), font=sub_font)

    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


class Leaderboard(commands.Cog, name="Leaderboard"):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="points", fallback="help")
    async def points_group(self, ctx: Context):
        """Points Table and Leaderboard calculation commands."""
        embed = ctx.embed(
            title="📊 Esports Points Table System",
            description=(
                "Generate tournament-grade standings with automatic score calculation & image generation.\n\n"
                "`/points calculate <results>` - Calculate and generate points table graphic\n"
                "`/points matrix` - View available scoring matrices (10-pt or 15-pt)\n\n"
                "**Input Example:**\n"
                "```\n"
                "1. Team Soul - 12 kills\n"
                "2. GodLike - 8 kills\n"
                "3. Team X - 4 kills\n"
                "```"
            ),
        )
        await ctx.send(embed=embed)

    @points_group.command(name="calculate")
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(
        title="Title of the match / tournament",
        results="Input team ranks and kills (one per line: e.g. 1. Team Soul - 10)",
        matrix="Scoring system: 10 (Modern PMGC/BGIS) or 15 (Classic)",
    )
    async def points_calc(
        self,
        ctx: Context,
        title: str,
        results: str,
        matrix: str = "10",
    ):
        """Calculate match results and output a high-res points table image."""
        await ctx.defer()

        parsed = parse_match_data(results, point_system=matrix)
        if not parsed:
            return await ctx.error(
                "Could not parse match results. Please ensure format is:\n`1. Team Name - 8 kills`"
            )

        # Generate PIL image
        img_buffer = generate_leaderboard_image(
            title=title, teams=parsed, subtitle=f"{matrix}-Point System • Overall Match Results"
        )
        file = discord.File(fp=img_buffer, filename="points_table.png")

        # Top 3 summary embed
        top3_text = []
        medals = ["🥇", "🥈", "🥉"]
        for i, t in enumerate(parsed[:3]):
            top3_text.append(
                f"{medals[i]} **{t['team']}** — **{t['total_pts']} Pts** ({t['place_pts']} Place + {t['kills']} Kills)"
            )

        embed = discord.Embed(
            title=f"🏆 {title} — Standings",
            description="\n".join(top3_text) if top3_text else "Standings calculated successfully.",
            color=self.bot.color,
        )
        embed.set_image(url="attachment://points_table.png")
        embed.set_footer(text=self.bot.footer)

        await ctx.send(embed=embed, file=file)

    @points_group.command(name="matrix")
    async def points_matrix(self, ctx: Context):
        """View available scoring point systems."""
        embed = ctx.embed(
            title="🎯 Point Scoring Matrices",
            description=(
                "**1. Standard PMGC/BGIS 10-Point Matrix:**\n"
                "• 1st: 10 pts\n• 2nd: 6 pts\n• 3rd: 5 pts\n• 4th: 4 pts\n• 5th: 3 pts\n• 6th: 2 pts\n• 7th-8th: 1 pt\n• 9th+: 0 pts\n• Kill: 1 pt\n\n"
                "**2. Classic 15-Point Matrix:**\n"
                "• 1st: 15 pts\n• 2nd: 12 pts\n• 3rd: 10 pts\n• 4th: 8 pts\n• 5th: 6 pts\n• 6th: 4 pts\n• 7th: 2 pts\n• 8th-12th: 1 pt\n• 13th+: 0 pts\n• Kill: 1 pt\n"
            ),
        )
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Leaderboard(bot))

