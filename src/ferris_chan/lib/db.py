import pathlib

import aiosqlite

DB_PATH = pathlib.Path(__file__).parents[3].joinpath("bot.db")
DB: aiosqlite.Connection | None = None

async def connect_db():
    global DB
    DB = await aiosqlite.connect(DB_PATH)

    return DB

async def close_db():
    global DB
    # ログイン失敗時など、接続前に呼ばれることもある
    if DB is None:
        return
    conn, DB = DB, None
    await conn.close()

async def commit_db():
    await DB.commit()

async def init_db():
    await connect_db()

    await DB.execute(
        """
            CREATE TABLE IF NOT EXISTS channels (
                guild_id   INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL
            )
        """
    )
    await DB.execute(
        """
            CREATE TABLE IF NOT EXISTS counter (
                id    INTEGER PRIMARY KEY CHECK (id = 1),
                value INTEGER NOT NULL
            )
        """
    )
    await DB.execute(
        """
            CREATE TABLE IF NOT EXISTS posts (
                post_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id TEXT NOT NULL,
                posted_date TEXT NOT NULL,
                ranking_message_id INTEGER
            )
        """
    )

    cursor = await DB.execute("PRAGMA table_info(posts)")
    columns = [row[1] for row in await cursor.fetchall()]

    if "ranking_message_id" not in columns:
        await DB.execute("ALTER TABLE posts ADD COLUMN ranking_message_id INTEGER")
    await DB.execute(
        """
        CREATE TABLE IF NOT EXISTS solvers (
            post_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            rank    INTEGER NOT NULL,
            PRIMARY KEY (post_id, user_id)
        )
        """
    )