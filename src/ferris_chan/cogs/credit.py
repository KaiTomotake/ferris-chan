import asyncio
import collections
import datetime
import io
import json
import pathlib
import random
import secrets
import typing
import unicodedata

from discord.ext import commands, tasks
import discord

from PIL import Image, ImageDraw, ImageFont

from lib import db
DB = db.DB

class CreditCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()

        self.bot = bot

    @discord.app_commands.command(name="credit", description="クレジットを表示します")
    async def credit(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("本BOTは、David Tolnay氏の [dtolnay/rust-quiz](https://github.com/dtolnay/rust-quiz) を利用しており、そのコンテンツは [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) に基づいて提供されています。")

async def setup(bot):
    await bot.add_cog(CreditCog(bot))