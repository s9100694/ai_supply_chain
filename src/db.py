import asyncio
import sys
from pathlib import Path

import asyncpg
import structlog

from src.config import get_settings
from src.logging_config import configure_logging

log = structlog.get_logger()

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


async def get_pool() -> asyncpg.Pool:
    settings = get_settings()
    return await asyncpg.create_pool(
        settings.database_url,
        min_size=1,
        max_size=5,
    )


async def migrate() -> None:
    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename    TEXT PRIMARY KEY,
                    applied_at  TIMESTAMPTZ DEFAULT now()
                )
                """
            )

            applied = {
                row["filename"]
                for row in await conn.fetch("SELECT filename FROM schema_migrations")
            }

            files = sorted(MIGRATIONS_DIR.glob("*.sql"))
            if not files:
                log.warning("no_migrations_found", dir=str(MIGRATIONS_DIR))
                return

            for sql_file in files:
                if sql_file.name in applied:
                    log.info("migration_skip", filename=sql_file.name)
                    continue

                log.info("migration_apply", filename=sql_file.name)
                sql = sql_file.read_text(encoding="utf-8")
                async with conn.transaction():
                    await conn.execute(sql)
                    await conn.execute(
                        "INSERT INTO schema_migrations (filename) VALUES ($1)",
                        sql_file.name,
                    )
                log.info("migration_done", filename=sql_file.name)
    finally:
        await pool.close()


def main() -> None:
    configure_logging()

    if len(sys.argv) < 2:
        print("Usage: python -m src.db <migrate>", file=sys.stderr)
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "migrate":
        asyncio.run(migrate())
    else:
        print(f"Unknown command: {cmd}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
