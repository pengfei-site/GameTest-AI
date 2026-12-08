from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from sqlalchemy import text

# When executed as a file, Python puts this script's directory (not the
# backend directory) at sys.path[0]. Add the backend root so "app" imports
# work regardless of the caller's current working directory.
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.db.session import create_engine  # noqa: E402


async def main() -> int:
    settings = get_settings()
    if settings.database_migration_role is not None:
        print("DEV_DB_VERIFY_FAIL: Runtime config must not set DATABASE_MIGRATION_ROLE")
        return 1

    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            row = (
                await connection.execute(
                    text(
                        """
                        SELECT
                            current_user,
                            session_user,
                            current_database(),
                            inet_server_addr()::text,
                            inet_server_port(),
                            to_regrole('gametest_dev_owner') IS NOT NULL
                                AS owner_role_exists,
                            CASE
                                WHEN to_regrole('gametest_dev_owner') IS NULL
                                    THEN NULL
                                ELSE pg_has_role(
                                    session_user,
                                    'gametest_dev_owner',
                                    'SET'
                                )
                            END AS can_set_owner
                        """
                    )
                )
            ).one()
        (
            current_user,
            session_user,
            database,
            server_address,
            server_port,
            owner_role_exists,
            can_set_owner,
        ) = row
        print(f"current_user={current_user}")
        print(f"session_user={session_user}")
        print(f"current_database={database}")
        print(f"server_address={server_address}")
        print(f"server_port={server_port}")
        print(f"owner_role_exists={owner_role_exists}")
        print(f"can_set_owner={can_set_owner}")
        if (
            current_user != "gametest_dev"
            or session_user != "gametest_dev"
            or database != "gametest_ai"
            or not owner_role_exists
            or can_set_owner
        ):
            print("DEV_DB_VERIFY_FAIL: Connected identity or effective role is unexpected")
            return 1
        print("DEV_DB_VERIFY_PASS")
        return 0
    except Exception as exc:
        # Driver messages identify SQL/schema errors; never print the URL or
        # exception context, which may contain connection configuration.
        original = getattr(exc, "orig", None)
        sqlstate = getattr(original, "sqlstate", None) or getattr(
            original, "pgcode", None
        )
        message = getattr(original, "message", None) or (
            str(original) if original is not None else str(exc)
        )
        message = " ".join(message.split())[:500]
        print(f"DEV_DB_VERIFY_FAIL: {type(exc).__name__}")
        if sqlstate:
            print(f"database_sqlstate={sqlstate}")
        if message:
            print(f"database_error={message}")
        return 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
