import subprocess
import sys
from pathlib import Path


def test_worker_process_import_registers_all_foreign_key_target_models() -> None:
    """验证独立 Worker 进程仅导入启动入口时，所有 ORM 外键目标表均已注册。"""
    check_registry = """
from app.ai_platform import worker_process  # noqa: F401
from app.infrastructure.db.base import Base

required_tables = {
    "users",
    "organizations",
    "projects",
    "ai_tasks",
    "requirement_analyses",
    "test_point_generation_batches",
    "test_points",
    "test_point_versions",
}
missing_tables = required_tables.difference(Base.metadata.tables)
assert not missing_tables, f"Worker ORM registry is missing tables: {sorted(missing_tables)}"
requirement_analysis = Base.metadata.tables["requirement_analyses"]
contract_column = requirement_analysis.c["analysis_contract_version"]
assert contract_column.nullable is True
assert contract_column.type.length == 80
assert contract_column.server_default is None
Base.metadata.sorted_tables
"""
    result = subprocess.run(
        [sys.executable, "-c", check_registry],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    failure_message = (
        f"独立 Worker ORM 元数据检查失败。\\nstdout:\\n{result.stdout}\\nstderr:\\n{result.stderr}"
    )
    assert result.returncode == 0, failure_message
