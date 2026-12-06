from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.config_service import provider_secret_aad
from app.ai_platform.models import AIProviderConfig
from app.ai_platform.secrets import AESGCMSecretStore


async def rotate_provider_credentials(
    session_factory: async_sessionmaker[AsyncSession],
    secret_store: AESGCMSecretStore,
    *,
    batch_size: int = 100,
    dry_run: bool = False,
    organization_id: UUID | None = None,
) -> int:
    """Re-encrypt provider credential envelopes with the active key in bounded batches."""
    if batch_size < 1 or batch_size > 1000:
        raise ValueError("batch_size must be between 1 and 1000")

    active_prefix = f"{AESGCMSecretStore._VERSION}.{secret_store.active_key_version}."
    last_id: UUID | None = None
    rotated = 0

    while True:
        async with session_factory() as session:
            statement = select(AIProviderConfig).where(
                func.left(AIProviderConfig.credential_secret_ref, len(active_prefix))
                != active_prefix
            )
            if organization_id is not None:
                statement = statement.where(
                    AIProviderConfig.organization_id == organization_id
                )
            if last_id is not None:
                statement = statement.where(AIProviderConfig.id > last_id)
            statement = (
                statement.order_by(AIProviderConfig.id)
                .limit(batch_size)
                .with_for_update()
            )
            rows = list((await session.scalars(statement)).all())
            if not rows:
                await session.rollback()
                break

            for provider in rows:
                provider.credential_secret_ref = secret_store.reencrypt(
                    provider.credential_secret_ref,
                    associated_data=provider_secret_aad(provider.organization_id, provider.id),
                )
                rotated += 1

            last_id = rows[-1].id
            if dry_run:
                await session.rollback()
            else:
                await session.commit()

            if len(rows) < batch_size:
                break

    return rotated
