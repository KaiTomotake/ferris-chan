import asyncio
import collections
import datetime
import json
import pathlib
import random
import typing
import unicodedata

from discord.ext import commands, tasks
import discord

from lib import db
DB = db.DB

JST = datetime.timezone(datetime.timedelta(hours=9))
JSON_PATH = pathlib.Path(__file__).parents[2].joinpath("../questions.json")

async def load_post(post_id: int) -> tuple[str, str] | None:
    return await (await DB.execute(
        "SELECT question_id, posted_date FROM posts WHERE post_id = ?",
        (post_id,),
    )).fetchone()

async def load_ranking_message_id(post_id: int) -> int | None:
    row = await (await DB.execute(
        "SELECT ranking_message_id FROM posts WHERE post_id = ?", (post_id,)
    )).fetchone()
    return row[0] if row else None

async def save_ranking_message_id(post_id: int, message_id: int) -> None:
    await DB.execute(
        "UPDATE posts SET ranking_message_id = ? WHERE post_id = ?",
        (message_id, post_id),
    )
    await db.commit_db()

def today_jst() -> str:
    return datetime.datetime.now(JST).date().isoformat()

def is_active(posted_date: str) -> bool:
    return posted_date == today_jst()

async def load_top_solvers(post_id: int, limit: int = 3) -> list[tuple[int, int]]:
    return await (await DB.execute(
        "SELECT rank, user_id FROM solvers WHERE post_id = ? ORDER BY rank LIMIT ?",
        (post_id, limit),
    )).fetchall()

def next_question_id(questions: dict[str, typing.Any], current: int | None) -> str:
    ids = sorted(int(k) for k in questions)
    if current is not None:
        for i in ids:
            if i > current:
                return str(i)
    return str(ids[0])

async def save_counter(value: int) -> None:
    await DB.execute(
        """
        INSERT INTO counter (id, value) VALUES (1, ?)
        ON CONFLICT(id) DO UPDATE SET value = excluded.value
        """,
        (value,),
    )
    await db.commit_db()

async def load_counter() -> int | None:
    row = await (await DB.execute("SELECT value FROM counter WHERE id = 1")).fetchone()
    return row[0] if row else None

solver_lock = asyncio.Lock()
ranking_locks: collections.defaultdict[int, asyncio.Lock] = collections.defaultdict(asyncio.Lock)
RANK_EMOJIS = {1: "🥇", 2: "🥈", 3: "🥉"}

class AnswerModal(discord.ui.Modal, title="回答"):
    answer = discord.ui.TextInput(label="答え", max_length=200)

    def __init__(self, post_id: int, question_id: str) -> None:
        super().__init__()
        self.post_id = post_id
        self.question_id = question_id

    def load_questions(self) -> dict[str, dict[str, typing.Any]]:
        with JSON_PATH.open(encoding="utf-8") as f:
            return json.load(f)

    async def add_solver(self, post_id: int, user_id: int) -> int | None:
        # 同時に正解した場合に順位が重複しないよう、確認から登録までを直列化する
        async with solver_lock:
            if await (await DB.execute(
                "SELECT 1 FROM solvers WHERE post_id = ? AND user_id = ?",
                (post_id, user_id),
            )).fetchone():
                return None
            (count,) = await (await DB.execute(
                "SELECT COUNT(*) FROM solvers WHERE post_id = ?", (post_id,)
            )).fetchone()
            rank = count + 1
            await DB.execute(
                "INSERT INTO solvers (post_id, user_id, rank) VALUES (?, ?, ?)",
                (post_id, user_id, rank),
            )
            await db.commit_db()
            return rank

    def normalize(self, text: str) -> str:
        return unicodedata.normalize("NFKC", text).strip()

    async def update_ranking(
        self, channel: discord.abc.Messageable, post_id: int, question_id: str
    ) -> None:
        async with ranking_locks[post_id]:
            lines = [
                f"{RANK_EMOJIS[r]} {r}位: <@{user_id}>"
                for r, user_id in await load_top_solvers(post_id)
            ]
            embed = discord.Embed(
                title=f"問題 #{question_id} 正解者ランキング",
                description="\n".join(lines),
            )
            message_id = await load_ranking_message_id(post_id)
            if message_id is not None:
                try:
                    await channel.get_partial_message(message_id).edit(embed=embed)
                    return
                except discord.NotFound:
                    pass
            message = await channel.send(embed=embed)
            await save_ranking_message_id(post_id, message.id)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        post = await load_post(self.post_id)
        if post is None or not is_active(post[1]):
            await interaction.response.send_message(
                "この問題の回答受付は終了しました。", ephemeral=True
            )
            return

        question = (await asyncio.to_thread(self.load_questions)).get(self.question_id)
        if question is None:
            await interaction.response.send_message(
                "問題データが見つかりませんでした。", ephemeral=True
            )
            return

        if self.normalize(self.answer.value) != self.normalize(str(question["answer"])):
            await interaction.response.send_message(
                f"❌ 不正解です。\n**ヒント:** {question['hint']}", ephemeral=True
            )
            return

        rank = await self.add_solver(self.post_id, interaction.user.id)
        if rank is None:
            await interaction.response.send_message(
                "✅ 正解です！（既に正解済みです）", ephemeral=True
            )
            return

        await interaction.response.send_message("✅ 正解です！", ephemeral=True)

        if rank <= 3 and interaction.channel is not None:
            await self.update_ranking(interaction.channel, self.post_id, self.question_id)

class AnswerButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"quiz:answer:(?P<post_id>[0-9]+)",
):
    def __init__(self, post_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="回答する",
                style=discord.ButtonStyle.primary,
                custom_id=f"quiz:answer:{post_id}",
            )
        )
        self.post_id = post_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[typing.Any],
        match: typing.Match[str],
        /,
    ) -> "AnswerButton":
        return cls(int(match["post_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        post = await load_post(self.post_id)
        if post is None or not is_active(post[1]):
            await interaction.response.defer()
            return
        await interaction.response.send_modal(AnswerModal(self.post_id, post[0]))

def build_view(post_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(AnswerButton(post_id))
    return view

class QuestionCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()

        self.bot = bot

    async def save_channel(self, guild_id: int, channel_id: int) -> None:
        await DB.execute(
            """
            INSERT INTO channels (guild_id, channel_id) VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id
            """,
            (guild_id, channel_id),
        )

        await db.commit_db()

    def load_questions(self) -> dict[str, dict[str, typing.Any]]:
        with JSON_PATH.open(encoding="utf-8") as f:
            return json.load(f)

    async def create_post(self, question_id: str) -> int:
        cur = await DB.execute(
            "INSERT INTO posts (question_id, posted_date) VALUES (?, ?)",
            (question_id, today_jst()),
        )
        await db.commit_db()
        return cur.lastrowid

    def build_question_content(self, question_id: str, question: dict[str, typing.Any]) -> str:
        return (
            f"**問題 #{question_id}**（難易度: {question['difficulty']}）\n"
            f"このプログラムの出力を答えよ。"
            f"```rs\n{question['code']}\n```"
        )

    def build_view(self, post_id: int) -> discord.ui.View:
        view = discord.ui.View(timeout=None)
        view.add_item(AnswerButton(post_id))
        return view

    async def load_channels(self) -> list[int]:
        cursor = await DB.execute("SELECT channel_id FROM channels")
        return [row[0] for row in await cursor.fetchall()]

    @discord.app_commands.command(name="set", description="問題を送信するチャンネルを設定します")
    @discord.app_commands.guild_only
    @discord.app_commands.default_permissions(administrator=True)
    @discord.app_commands.describe(channel="問題を送信するチャンネル")
    async def set_question_channel(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await self.save_channel(channel.guild.id, channel.id)
        embed = discord.Embed(title="問題を送信するチャンネルを設定しました")
        embed.add_field(name="チャンネル", value=channel.mention, inline=False)
        await interaction.response.send_message(embed=embed)

    @discord.app_commands.command(name="question", description="指定した難易度の問題をランダムに出題します")
    @discord.app_commands.guild_only
    @discord.app_commands.describe(difficulty="問題の難易度")
    async def random_question(self, interaction: discord.Interaction, difficulty: int) -> None:
        questions = await asyncio.to_thread(self.load_questions)
        candidates = [qid for qid, q in questions.items() if q["difficulty"] == difficulty]
        if not candidates:
            await interaction.response.send_message(
                f"難易度 {difficulty} の問題はありません。", ephemeral=True
            )
            return

        question_id = random.choice(candidates)
        post_id = await self.create_post(question_id)
        await interaction.response.send_message(
            self.build_question_content(question_id, questions[question_id]),
            view=build_view(post_id),
        )

    @tasks.loop(time=datetime.time(hour=5, minute=0, tzinfo=JST))
    async def daily_question(self) -> None:
        # ログ用チャンネルへの送信に失敗しても、出題は続ける
        log_channel = self.bot.get_channel(1576202936822927512)
        if log_channel is not None:
            try:
                await log_channel.send("start daily_question...")
            except Exception as e:
                print(f"開始ログの送信に失敗しました: {e!r}")
        try:
            questions = await asyncio.to_thread(self.load_questions)
            question_id = next_question_id(questions, await load_counter())
            await save_counter(int(question_id))
        except Exception as e:
            print(f"問題の読み込みに失敗しました: {e!r}")
            return

        content = self.build_question_content(question_id, questions[question_id])
        for channel_id in await self.load_channels():
            try:
                channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
                post_id = await self.create_post(question_id)
                await channel.send(content, view=build_view(post_id))
            except Exception as e:
                print(f"チャンネル {channel_id} への出題に失敗しました: {e!r}")

    @daily_question.before_loop
    async def before_daily_question(self) -> None:
        await self.bot.wait_until_ready()

    @commands.Cog.listener("on_ready")
    async def on_ready(self):
        # on_ready は再接続のたびに呼ばれる
        if not self.daily_question.is_running():
            self.daily_question.start()

async def setup(bot):
    await bot.add_cog(QuestionCog(bot))