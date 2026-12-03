from __future__ import annotations

import argparse
import asyncio

from app.ai_platform.rotation import rotate_provider_credentials
from app.ai_platform.secrets import create_secret_store
from app.core.config import get_settings
from app.infrastructure.db.session import create_engine, create_session_factory


async def _run(*, batch_size: int, dry_run: bool) -> int:
    settings = get_settings()
    secret_store = create_secret_store(settings)
    engine = create_engine(settings)
    try:
        session_factory = create_session_factory(engine)
        return await rotate_provider_credentials(
            session_factory,
            secret_store,
            batch_size=batch_size,
            dry_run=dry_run,
        )
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Re-encrypt stored AI Provider credentials with the active key version."
    )
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    rotated = asyncio.run(_run(batch_size=args.batch_size, dry_run=args.dry_run))
    action = "would rotate" if args.dry_run else "rotated"
    print(f"Provider credential envelopes {action}: {rotated}")


if __name__ == "__main__":
    main()
