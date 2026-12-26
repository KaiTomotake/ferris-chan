import discord

from discord.ext import commands

from lib import db

import importlib
import os

class Client(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        super().__init__(intents=intents, command_prefix=commands.when_mentioned_or("!"), help_command=None, strip_after_prefix=True)

    async def setup_hook(self) -> None:
        await db.init_db()

        quesion = importlib.import_module("cogs.question")
        verify = importlib.import_module("cogs.verify")

        self.add_dynamic_items(quesion.AnswerButton, verify.VerificationButton)
        await self.load_extension("cogs.question")
        await self.load_extension("cogs.verify")
        await self.load_extension("cogs.credit")
        await self.load_extension("cogs.compiler")
        await self.load_extension("cogs.help")

        if os.environ.get('DEBUG') == "1":
            await self.load_extension("jishaku")

        await self.tree.sync()

    async def close(self) -> None:
        try:
            await super().close()
        finally:
            await db.close_db()