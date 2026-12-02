import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class StoredObject:
    provider: str
    bucket: str
    object_key: str
    size_bytes: int
    sha256: str


class StorageBackend(Protocol):
    async def put(self, organization_id: UUID, file_id: UUID, content: bytes) -> StoredObject: ...
    async def get(self, bucket: str, object_key: str) -> bytes: ...
    async def delete(self, bucket: str, object_key: str) -> None: ...


class LocalFilesystemStorage:
    """Development adapter. Production deployments should inject an S3-compatible adapter."""

    provider = "local"
    bucket = "gametest-local"

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, bucket: str, object_key: str) -> Path:
        candidate = (self.root / bucket / object_key).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("Invalid object key")
        return candidate

    async def put(self, organization_id: UUID, file_id: UUID, content: bytes) -> StoredObject:
        object_key = f"{organization_id}/{file_id}"
        path = self._path(self.bucket, object_key)

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        await asyncio.to_thread(write)
        return StoredObject(
            provider=self.provider,
            bucket=self.bucket,
            object_key=object_key,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        )

    async def get(self, bucket: str, object_key: str) -> bytes:
        path = self._path(bucket, object_key)
        return await asyncio.to_thread(path.read_bytes)

    async def delete(self, bucket: str, object_key: str) -> None:
        path = self._path(bucket, object_key)
        await asyncio.to_thread(path.unlink, missing_ok=True)
