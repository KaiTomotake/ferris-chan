from discord.ext import commands
import discord

class HelpCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()

        self.bot = bot

    @discord.app_commands.command(name="help", description="Botのコマンド一覧を表示します。")
    async def help(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=discord.Embed(title=f"{self.bot.user.display_name}のコマンド一覧")
            .add_field(name="Bot関連のコマンド", value="""</help:1587337226919088189>
> Botのコマンド一覧を表示します。
</ping:1587337226919088190>
> Botが動いているかを確認します。
</credit:1579423763215163484>
> クレジットを表示します
""", inline=False)
            .add_field(name="クイズ関連のコマンド", value="""</set:1579397448047005746>
> 問題を送信するチャンネルを設定します
</question:1579397448047005747>
> 指定した難易度の問題をランダムに出題します
""", inline=False)
            .add_field(name="認証関連のコマンド", value="""</verify:1583524050007761038>
> 認証パネルを設置します
""", inline=False)
            .add_field(name="Rust関連のコマンド", value=f"""`@{interaction.guild.me.name} compile`
> Rustをコンパイルします。
""", inline=False)
        )

    @discord.app_commands.command(name="ping", description="Botが動いているかを確認します。")
    async def ping(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(f'Pong! {round(self.bot.latency, 2)}ms')

async def setup(bot):
    await bot.add_cog(HelpCog(bot))