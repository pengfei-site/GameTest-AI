from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.db.session import create_engine  # noqa: E402


async def main() -> int:
    env_file = BACKEND_ROOT / ".env.dev"
    if not env_file.is_file():
        print("DEV_DATA_CHECK_FAIL: Missing backend/.env.dev")
        return 1
    if os.environ.get("DATABASE_URL"):
        print(
            "DEV_DATA_CHECK_FAIL: Process-level DATABASE_URL overrides backend/.env.dev; "
            "temporarily clear it and rerun"
        )
        return 1

    # This script may be launched from the repository root or another working directory.
    # Select the private Dev environment explicitly; never add an implicit global .env fallback.
    os.environ["APP_SETTINGS_FILE"] = str(env_file)
    try:
        settings = get_settings()
    except Exception as exc:
        print(f"DEV_DATA_CHECK_FAIL: Settings configuration error ({type(exc).__name__})")
        return 1
    if settings.database_migration_role is not None:
        print("DEV_DATA_CHECK_FAIL: Runtime config must not set DATABASE_MIGRATION_ROLE")
        return 1

    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            async with connection.begin():
                await connection.execute(text("SET TRANSACTION READ ONLY"))
                row = (
                    await connection.execute(
                        text(
                            """
                            SELECT
                                current_user AS db_user,
                                session_user AS session_user,
                                current_database() AS database_name,
                                (SELECT count(*) FROM public.users
                                 WHERE status = 'active') AS active_users,
                                (SELECT count(*) FROM public.organizations
                                 WHERE status = 'active') AS active_organizations,
                                (SELECT count(*) FROM public.memberships
                                 WHERE status = 'active') AS active_memberships,
                                (SELECT count(*) FROM public.projects
                                 WHERE deleted_at IS NULL) AS active_projects
                            """
                        )
                    )
                ).one()

        db_user, session_user, database, users, orgs, memberships, projects = row
        print(f"current_user={db_user}")
        print(f"session_user={session_user}")
        print(f"current_database={database}")
        print(f"active_users={users}")
        print(f"active_organizations={orgs}")
        print(f"active_memberships={memberships}")
        print(f"active_projects={projects}")
        if db_user != "gametest_dev" or session_user != "gametest_dev" or database != "gametest_ai":
            print("DEV_DATA_CHECK_FAIL: Connected identity or database is unexpected")
            return 1
        print("DEV_DATA_CHECK_PASS: Read-only business data inspection completed")
        return 0
    except Exception as exc:
        original = getattr(exc, "orig", None)
        sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        print(f"DEV_DATA_CHECK_FAIL: {type(exc).__name__}")
        if sqlstate:
            print(f"database_sqlstate={sqlstate}")
        return 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
