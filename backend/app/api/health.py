from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from app.requirements.contracts import (
    REQUIREMENT_ANALYSIS_CONTRACT_ENABLED,
    REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
)

router = APIRouter(tags=["health"])


@router.get("/health/live", summary="Liveness probe")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness probe", response_model=None)
async def readiness(request: Request) -> dict[str, str] | JSONResponse:
    """Check that the API can execute a lightweight query against its database."""
    try:
        async with request.app.state.db_engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "unavailable"},
        )
    return {"status": "ok", "database": "ok"}


@router.get(
    "/health/requirement-analysis-contract",
    summary="Requirement Analysis contract gate status",
)
async def requirement_analysis_contract_status() -> dict[str, object]:
    """Expose the non-sensitive contract identity and gate state for safe preflight checks."""
    return {
        "contract_version": REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
        "enabled": REQUIREMENT_ANALYSIS_CONTRACT_ENABLED,
    }
