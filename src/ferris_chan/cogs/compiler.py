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

CODE_BLOCK = re.compile(r'```(?:(?:rust|rs)?[ \t]*\n)?(.*?)```', re.DOTALL | re.IGNORECASE)

# embed の上限(説明文4096文字・合計6000文字)に収まる長さ
MAX_OUTPUT_LENGTH = 2500

def extract_code(text: str) -> str:
    match = CODE_BLOCK.search(text)
    return match[1] if match else text

def join_lines(lines: list[dict[str, typing.Any]] | None) -> str:
    # APIは改行を除いた1行ごとの配列で出力を返す
    return "\n".join(item.get("text", "") for item in lines or [])

class RustCompiler(commands.Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()

        self.bot = bot

    def remove_ansi(self, text: str) -> str:
        return ANSI_ESCAPE.sub('', text)

    def format_output(self, text: str) -> str:
        text = self.remove_ansi(text).replace("```", "`\u200b`\u200b`")
        if len(text) > MAX_OUTPUT_LENGTH:
            text = text[:MAX_OUTPUT_LENGTH] + "\n...(省略)"
        return f"```\n{text}\n```"

    @commands.command(name="compile", description="Rustをコンパイルします。")
    async def compiler_command(self, ctx: commands.Context, *, code: str):
        async with ctx.typing():
            source_code = extract_code(code)
            async with aiohttp.ClientSession() as session:
                payload = {
                    "source": source_code,
                    "options": {
                        "userArguments": "--crate-type=bin --edition=2024 -O",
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

                try:
                    async with session.post(headers=HEADERS, json=payload, url=URL) as resp:
                        resp.raise_for_status()
                        result = await resp.json()
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                    print(f"コンパイルAPIの呼び出しに失敗しました: {e!r}")
                    await ctx.reply("コンパイラに接続できませんでした。時間を置いて再度お試しください。")
                    return

                stdout = join_lines(result.get("stdout"))
                stderr = join_lines(result.get("stderr"))
                # コンパイルエラーの詳細は buildResult 側に入る
                build_result = result.get("buildResult") or {}
                if build_result.get("code", 0) != 0:
                    stderr = join_lines(build_result.get("stderr")) or stderr

                embeds = []
                if stdout:
                    embeds.append(discord.Embed(description=self.format_output(stdout), title="出力結果"))
                if stderr:
                    embeds.append(discord.Embed(description=self.format_output(stderr), title="エラー結果"))
                if not embeds:
                    embeds.append(discord.Embed(description="出力結果はありません。"))
                embeds[-1].set_author(name=ctx.author.name, icon_url=ctx.author.display_avatar.url)

                await ctx.reply(embeds=embeds)

async def setup(bot):
    await bot.add_cog(RustCompiler(bot))