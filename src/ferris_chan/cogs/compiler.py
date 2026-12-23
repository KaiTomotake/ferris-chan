import asyncio
import collections
import datetime
import io
import json
import pathlib
import random
import re
import secrets
import typing
import unicodedata

import aiohttp
from discord.ext import commands, tasks
import discord

from PIL import Image, ImageDraw, ImageFont

COMPILER_ID = "r1850"
URL = f"https://godbolt.org/api/compiler/{COMPILER_ID}/compile"
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json"
}

ANSI_ESCAPE = re.compile(
    r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])'
)

class RustCompiler(commands.Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()

        self.bot = bot

    def remove_ansi(self, text: str) -> str:
        return ANSI_ESCAPE.sub('', text)

    @commands.command(name="compile", description="Rustをコンパイルします。")
    async def compiler_command(self, ctx: commands.Context, *, code: str):
        async with ctx.typing():
            source_code = code.removeprefix("```").removesuffix("```").removeprefix("rust").removeprefix("rs")
            async with aiohttp.ClientSession() as session:
                payload = {
                    "source": source_code,
                    "options": {
                        "userArguments": "--crate-type=bin -O",
                        "executeParameters": {
                            "args": [],
                            "stdin": ""
                        },
                        "compilerOptions": {
                            "executorRequest": True,
                            "skipAsm": True
                        },
                        "filters": {
                            "execute": True
                        }
                    },
                    "lang": "rust"
                }

                async with session.post(headers=HEADERS, json=payload, url=URL) as resp:
                    result = await resp.json()
                    stdout = "".join(
                        item.get("text", "")
                        for item in result.get("stdout", [])
                    )

                    stderr = "".join(
                        item.get("text", "")
                        for item in result.get("stderr", [])
                    )

                    embeds = []
                    if stdout:
                        embeds.append(discord.Embed(description=f"{self.remove_ansi(stdout)}", title="出力結果"))
                    if stderr:
                        embeds.append(discord.Embed(description=f"{self.remove_ansi(stderr)}", title="エラー結果"))
                    if embeds == []:
                        embeds.append(discord.Embed(description="出力結果はありません。").set_author(name=f"{ctx.author.name}", icon_url=ctx.author.display_avatar.url))
                    else:
                        embeds[-1].set_author(name=f"{ctx.author.name}", icon_url=ctx.author.display_avatar.url)

                    await ctx.reply(
                        embeds=embeds
                    )

async def setup(bot):
    await bot.add_cog(RustCompiler(bot))