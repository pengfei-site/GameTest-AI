from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_liveness_endpoint() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
