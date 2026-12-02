"""结构化需求分析任务 Repository。

使用独立任务表防止同一文档版本被并发重复分析。
历史分析结果仍由 requirement_analyses 保存，不受任务状态约束。
"""
import uuid

from database.connection import get_connection


def _ensure_job_schema() -> None:
    """兼容已存在的本地数据库，首次使用时自动补齐任务表和防重索引。"""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS requirement_analysis_jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                document_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'running'
                    CHECK (status IN ('pending', 'running', 'completed', 'failed')),
                error_message TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                completed_at TEXT,
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE RESTRICT,
                FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE RESTRICT
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_requirement_analysis_jobs_document
            ON requirement_analysis_jobs(document_id, status)
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_requirement_analysis_jobs_one_active
            ON requirement_analysis_jobs(document_id)
            WHERE status IN ('pending', 'running')
            """
        )


def acquire_requirement_analysis_job(
    project_id: str,
    document_id: str,
    stale_after_minutes: int = 30,
) -> str | None:
    """原子申请并启动任务；已有 pending/running 任务时返回 None。"""
    if not project_id or not document_id:
        raise ValueError("project_id 和 document_id 不能为空")

    _ensure_job_schema()
    job_id = str(uuid.uuid4())

    with get_connection(write=True) as conn:
        # 先回收超时任务，避免进程异常退出后永久占用文档。
        # 必须先取得写锁，再执行超时回收与活动任务检查，
        # 否则 SQLite 的隐式事务会导致后续 BEGIN IMMEDIATE 报错。
        conn.execute("BEGIN IMMEDIATE")

        conn.execute(
            """
            UPDATE requirement_analysis_jobs
            SET status = 'failed',
                error_message = '任务超时，已自动释放执行锁',
                updated_at = CURRENT_TIMESTAMP,
                completed_at = CURRENT_TIMESTAMP
            WHERE document_id = ?
              AND status IN ('pending', 'running')
              AND updated_at < datetime('now', ?)
            """,
            (document_id, f"-{int(stale_after_minutes)} minutes"),
        )

        # 部分唯一索引进一步兜底，防止重复活动任务。
        active = conn.execute(
            """
            SELECT id FROM requirement_analysis_jobs
            WHERE document_id = ?
              AND status IN ('pending', 'running')
            LIMIT 1
            """,
            (document_id,),
        ).fetchone()
        if active:
            return None

        project = conn.execute(
            "SELECT id, status FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()
        if project is None:
            raise ValueError("所属游戏项目不存在")
        if project["status"] != "active":
            raise ValueError("已归档项目不能创建新的需求分析任务")

        document = conn.execute(
            """
            SELECT id, project_id, is_deleted
            FROM documents
            WHERE id = ?
            """,
            (document_id,),
        ).fetchone()
        if document is None:
            raise ValueError("策划文档不存在")
        if document["project_id"] != project_id:
            raise ValueError("策划文档不属于当前游戏项目")
        if document["is_deleted"]:
            raise ValueError("已删除的策划文档不能创建新的需求分析任务")

        conn.execute(
            """
            INSERT INTO requirement_analysis_jobs (
                id, project_id, document_id, status
            )
            VALUES (?, ?, ?, 'running')
            """,
            (job_id, project_id, document_id),
        )

    return job_id


def finish_requirement_analysis_job(
    job_id: str,
    *,
    status: str,
    error_message: str = "",
) -> None:
    """结束任务并记录结果；允许 completed/failed 两种终态。"""
    if status not in {"completed", "failed"}:
        raise ValueError("任务终态只能是 completed 或 failed")

    with get_connection(write=True) as conn:
        cursor = conn.execute(
            """
            UPDATE requirement_analysis_jobs
            SET status = ?,
                error_message = ?,
                updated_at = CURRENT_TIMESTAMP,
                completed_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'running'
            """,
            (status, str(error_message)[:2000], job_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("分析任务不存在或已结束，无法更新任务状态")


def get_active_requirement_analysis_job(document_id: str) -> dict | None:
    """查询文档当前正在执行的分析任务。"""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM requirement_analysis_jobs
            WHERE document_id = ?
              AND status IN ('pending', 'running')
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (document_id,),
        ).fetchone()
    return dict(row) if row else None
