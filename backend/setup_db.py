import asyncio
import asyncpg  # type: ignore[import-untyped]


async def go() -> None:
    conn = await asyncpg.connect(
        user="bubi", host="127.0.0.1", port=5432, database="template1"
    )
    dbs = await conn.fetch("SELECT datname FROM pg_database")
    names = [r["datname"] for r in dbs]
    print("Databases:", names)
    if "bubi" not in names:
        await conn.execute("CREATE DATABASE bubi ENCODING 'UTF8'")
        print("Created database bubi")
    await conn.close()


asyncio.run(go())
