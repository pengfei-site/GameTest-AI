import argparse
import asyncio
import getpass
from datetime import UTC, datetime

from app.core.config import get_settings
from app.files.service import StoredFileService
from app.files.storage import LocalFilesystemStorage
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


async def purge_expired_files(batch_size: int) -> None:
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    storage = LocalFilesystemStorage(settings.file_storage_local_root)
    total = 0
    try:
        while True:
            async with factory() as session:
                service = StoredFileService(session, storage)
                purged = await service.purge_expired(
                    retention_days=settings.file_deleted_retention_days,
                    batch_size=batch_size,
                )
            total += purged
            if purged < batch_size:
                break
        print(
            f"Purged {total} expired file(s) "
            f"(retention: {settings.file_deleted_retention_days} day(s))"
        )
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
    purge = commands.add_parser(
        "purge-expired-files",
        help="Permanently remove soft-deleted files after the configured retention window",
    )
    purge.add_argument("--batch-size", type=int, default=100, choices=range(1, 1001))
    args = parser.parse_args()
    if args.command == "create-user":
        password = getpass.getpass("Initial password (minimum 12 characters): ")
        if len(password) < 12:
            parser.error("Password must contain at least 12 characters")
        asyncio.run(create_user(args.email, args.display_name, password))
    elif args.command == "purge-expired-files":
        asyncio.run(purge_expired_files(args.batch_size))


if __name__ == "__main__":
    main()
