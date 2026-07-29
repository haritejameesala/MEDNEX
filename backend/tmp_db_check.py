import asyncio
from app.core.database import engine

async def main() -> None:
    try:
        async with engine.connect() as conn:
            await conn.execute(__import__('sqlalchemy').text('SELECT 1'))
            print('connected')
    except Exception as exc:
        print(type(exc).__name__, exc)

asyncio.run(main())
