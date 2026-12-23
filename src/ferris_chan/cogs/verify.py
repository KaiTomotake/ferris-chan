import io
import pathlib
import secrets
import typing

from discord.ext import commands, tasks
import discord

from PIL import Image, ImageDraw, ImageFont

from lib import db
DB = db.DB

CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
VERIFY_BUTTON_TEMPLATE = r"verify:(?P<method>one_click|math|image):(?P<role_id>[1-9][0-9]{0,19})"


def can_assign_role(guild: discord.Guild, role: discord.Role) -> bool:
    bot_member = guild.me
    return (
        role.guild.id == guild.id
        and not role.is_default()
        and not role.managed
        and bot_member is not None
        and bot_member.guild_permissions.manage_roles
        and role < bot_member.top_role
    )

def generate_captcha_text(length: int = 5) -> str:
    return "".join(secrets.choice(CAPTCHA_ALPHABET) for _ in range(length))

def generate_captcha_choices(answer: str) -> list[str]:
    choices = {answer}
    while len(choices) < 5:
        choices.add(generate_captcha_text(len(answer)))
    result = list(choices)
    secrets.SystemRandom().shuffle(result)
    return result

def generate_captcha_image(text: str) -> discord.File:
    width, height = 220, 80
    image = Image.new("RGB", (width, height), color=(245, 245, 245))
    draw = ImageDraw.Draw(image)
    for _ in range(400):
        x, y = secrets.randbelow(width), secrets.randbelow(height)
        shade = secrets.randbelow(121) + 100
        draw.point((x, y), fill=(shade, shade, shade))
    for _ in range(6):
        points = [
            (secrets.randbelow(width), secrets.randbelow(height))
            for _ in range(2)
        ]
        shade = secrets.randbelow(51) + 150
        draw.line(points, fill=(shade, shade, shade), width=1)

    try:
        font = ImageFont.load_default(size=36)
    except TypeError:
        font = ImageFont.load_default()
    bounds = draw.textbbox((0, 0), text, font=font)
    x = (width - (bounds[2] - bounds[0])) // 2
    y = (height - (bounds[3] - bounds[1])) // 2
    draw.text((x, y), text, fill=(20, 20, 20), font=font)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return discord.File(buffer, filename="captcha.png")

async def grant_verification_role(
    interaction: discord.Interaction, role_id: int, reason: str
) -> None:
    guild = interaction.guild
    if guild is None or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message(
            "サーバー内でのみ認証できます。", ephemeral=True
        )
        return

    role = guild.get_role(role_id)
    if role is None or not can_assign_role(guild, role):
        await interaction.response.send_message(
            "ロールが見つからないか、BOTが付与できません。", ephemeral=True
        )
        return
    if role in interaction.user.roles:
        await interaction.response.send_message("既に認証済みです。", ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await interaction.user.add_roles(role, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send(
            "権限不足でロールを付与できません。", ephemeral=True
        )
        return
    except discord.HTTPException:
        print("認証ロールの付与に失敗しました")
        await interaction.followup.send(
            "通信エラーでロールを付与できませんでした。時間を置いて再度お試しください。",
            ephemeral=True,
        )
        return
    await interaction.followup.send("認証に成功しました。", ephemeral=True)

class VerificationCaptchaModal(discord.ui.Modal):
    def __init__(
        self,
        role_id: int,
        user_id: int,
        answer: str,
        title: str,
        label: str,
        reason: str,
        max_length: int,
    ) -> None:
        super().__init__(title=title, timeout=600)
        self.role_id = role_id
        self.user_id = user_id
        self.answer = answer
        self.reason = reason
        self.answer_input = discord.ui.TextInput(
            label=label, min_length=1, max_length=max_length
        )
        self.add_item(self.answer_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "この認証は開始したユーザーのみ回答できます。", ephemeral=True
            )
            return
        if self.answer_input.value.strip().upper() != self.answer.upper():
            await interaction.response.send_message(
                "不正解です。もう一度お試しください。", ephemeral=True
            )
            return
        await grant_verification_role(interaction, self.role_id, self.reason)

class ImageCaptchaSelect(discord.ui.Select):
    def __init__(self, answer: str, role_id: int, choices: list[str]) -> None:
        super().__init__(
            placeholder="正しいものを選択",
            options=[
                discord.SelectOption(label=choice, value=choice) for choice in choices
            ],
            min_values=1,
            max_values=1,
        )
        self.answer = answer
        self.role_id = role_id

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.values[0] != self.answer:
            await interaction.response.send_message(
                "不正解です。もう一度お試しください。", ephemeral=True
            )
            return
        await grant_verification_role(interaction, self.role_id, "認証(画像認証)")

class ImageCaptchaView(discord.ui.View):
    def __init__(self, role_id: int, user_id: int, answer: str) -> None:
        super().__init__(timeout=120)
        self.user_id = user_id
        self.add_item(
            ImageCaptchaSelect(answer, role_id, generate_captcha_choices(answer))
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.user_id:
            return True
        await interaction.response.send_message(
            "この認証は開始したユーザーのみ回答できます。", ephemeral=True
        )
        return False

class VerificationButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=VERIFY_BUTTON_TEMPLATE,
):
    def __init__(self, method: str, role_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="認証",
                style=discord.ButtonStyle.primary,
                custom_id=f"verify:{method}:{role_id}",
            )
        )
        self.method = method
        self.role_id = role_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[typing.Any],
        match: typing.Match[str],
        /,
    ) -> "VerificationButton":
        return cls(match["method"], int(match["role_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.method == "one_click":
            await grant_verification_role(
                interaction, self.role_id, "認証(ワンクリック)"
            )
            return
        if self.method == "math":
            left = secrets.randbelow(10) + 1
            right = secrets.randbelow(10) + 1
            await interaction.response.send_modal(
                VerificationCaptchaModal(
                    self.role_id,
                    interaction.user.id,
                    str(left + right),
                    "計算式認証",
                    f"{left} + {right} =",
                    "認証(計算式)",
                    2,
                )
            )
            return

        answer = generate_captcha_text()
        embed = discord.Embed(
            title="画像認証",
            description="画像にある文字を選択してください。",
            color=discord.Colour.blurple(),
        )
        embed.set_image(url="attachment://captcha.png")
        await interaction.response.send_message(
            embed=embed,
            file=generate_captcha_image(answer),
            view=ImageCaptchaView(self.role_id, interaction.user.id, answer),
            ephemeral=True,
        )

class VerifyCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()

        self.bot = bot

    @discord.app_commands.command(name="verify", description="認証パネルを設置します")
    @discord.app_commands.guild_only
    @discord.app_commands.default_permissions(administrator=True)
    @discord.app_commands.choices(verify_type=[
        discord.app_commands.Choice(name="ワンクリック", value="one_click"),
        discord.app_commands.Choice(name="計算式", value="math"),
        discord.app_commands.Choice(name="画像認証", value="image"),
    ])
    @discord.app_commands.describe(
        role="認証後に付与するロール",
        verify_type="認証方法",
        title="パネルのタイトル",
        description="パネルの説明文",
        image="パネルの画像",
    )
    async def verify(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
        verify_type: discord.app_commands.Choice[str],
        title: str = "認証パネル",
        description: str = "以下のボタンから認証を行ってください。",
        image: discord.Attachment | None = None,
    ) -> None:
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "サーバー内でのみ利用できます。", ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "この機能は管理者のみ利用できます。", ephemeral=True
            )
            return
        if not can_assign_role(guild, role):
            await interaction.response.send_message(
                "このロールを付与するには、BOTのManage Roles権限と、対象ロールより上のBOTロールが必要です。",
                ephemeral=True,
            )
            return
        if not title.strip() or len(title) > 256 or len(description) > 4096:
            await interaction.response.send_message(
                "タイトルは1〜256文字、説明文は4096文字以内で指定してください。",
                ephemeral=True,
            )
            return
        if image is not None and not (image.content_type or "").startswith("image/"):
            await interaction.response.send_message(
                "画像ファイルを指定してください。", ephemeral=True
            )
            return
        channel = interaction.channel
        if not isinstance(channel, discord.abc.Messageable):
            await interaction.response.send_message(
                "このチャンネルにはパネルを設置できません。", ephemeral=True
            )
            return

        panel_embed = discord.Embed(
            title=title,
            description=description,
            color=discord.Colour.blurple(),
        )
        view = discord.ui.View(timeout=None)
        view.add_item(VerificationButton(verify_type.value, role.id))

        await interaction.response.defer(ephemeral=True)
        try:
            if image is None:
                await channel.send(embed=panel_embed, view=view)
            else:
                # コマンドの添付ファイルは一時的なものなので、パネルに添付し直す
                filename = f"panel{pathlib.Path(image.filename).suffix}"
                file = await image.to_file(filename=filename)
                panel_embed.set_image(url=f"attachment://{filename}")
                await channel.send(embed=panel_embed, view=view, file=file)
        except discord.Forbidden:
            await interaction.followup.send(
                "このチャンネルにパネルを送信する権限がありません。", ephemeral=True
            )
            return
        except discord.HTTPException:
            print("認証パネルの送信に失敗しました")
            await interaction.followup.send(
                "通信エラーでパネルを設置できませんでした。時間を置いて再度お試しください。",
                ephemeral=True,
            )
            return
        await interaction.followup.send(
            f"認証パネルを設置しました。種類: {verify_type.name} / ロール: {role.mention}",
            ephemeral=True,
        )


async def setup(bot):
    await bot.add_cog(VerifyCog(bot))