from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.projects.service import ProjectService

ORG_ID = UUID("00000000-0000-4000-8000-000000000001")
PROJECT_ID = UUID("00000000-0000-4000-8000-000000000002")


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class FakeSession:
    def __init__(self, project):
        self.project = project
        self.commits = 0
        self.refreshed = []

    async def execute(self, _statement):
        return FakeResult(self.project)

    async def commit(self):
        self.commits += 1

    async def refresh(self, instance):
        self.refreshed.append(instance)


def make_project(status: str, previous_status: str | None = None):
    return SimpleNamespace(
        id=PROJECT_ID,
        organization_id=ORG_ID,
        status=status,
        deleted_at=object(),
        deleted_previous_status=previous_status,
    )


@pytest.mark.parametrize("previous_status", ["active", "archived"])
@pytest.mark.asyncio
async def test_restore_recovers_exact_pre_delete_status(previous_status: str):
    project = make_project("archived", previous_status)
    session = FakeSession(project)

    restored = await ProjectService(session).restore(ORG_ID, PROJECT_ID)

    assert restored.status == previous_status
    assert restored.deleted_at is None
    assert restored.deleted_previous_status is None
    assert session.commits == 1
    assert session.refreshed == [project]


@pytest.mark.asyncio
async def test_restore_uses_active_for_legacy_row_without_saved_status():
    project = make_project("archived", None)
    session = FakeSession(project)

    restored = await ProjectService(session).restore(ORG_ID, PROJECT_ID)

    assert restored.status == "active"
    assert restored.deleted_at is None
    assert restored.deleted_previous_status is None


@pytest.mark.parametrize("previous_status", ["active", "archived"])
@pytest.mark.asyncio
async def test_soft_delete_saves_status_before_archiving(previous_status: str):
    project = make_project(previous_status)
    session = FakeSession(project)

    await ProjectService(session).soft_delete(ORG_ID, PROJECT_ID)

    assert project.deleted_previous_status == previous_status
    assert project.deleted_at is not None
    assert project.status == "archived"
    assert session.commits == 1


@pytest.mark.asyncio
async def test_restore_returns_not_found_when_project_is_not_deleted():
    session = FakeSession(None)

    with pytest.raises(HTTPException) as exc_info:
        await ProjectService(session).restore(ORG_ID, PROJECT_ID)

    assert exc_info.value.status_code == 404
    assert session.commits == 0
