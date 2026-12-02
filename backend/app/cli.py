import argparse
import asyncio
import getpass
from datetime import UTC, datetime

from app.core.config import get_settings
from app.identity.models import User
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory


async def create_user(email: str, display_name: str, password: str) -> None:
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            user = User(
                email_normalized=email.strip().casefold(),
                password_hash=hash_password(password),
                display_name=display_name.strip(),
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            session.add(user)
            await session.commit()
            print(f"Created active user {user.email_normalized} ({user.id})")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="GameTest AI backend administration")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser(
        "create-user", help="Provision an account from a trusted operator shell"
    )
    create.add_argument("--email", required=True)
    create.add_argument("--display-name", required=True)
    args = parser.parse_args()
    password = getpass.getpass("Initial password (minimum 12 characters): ")
    if len(password) < 12:
        parser.error("Password must contain at least 12 characters")
    asyncio.run(create_user(args.email, args.display_name, password))


if __name__ == "__main__":
    main()
