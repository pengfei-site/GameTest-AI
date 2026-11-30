
import json
import uuid

from database.connection import get_connection


def create_requirement_analysis(
    project_id: str,
    document_id: str,
    module: str,
    summary: str,
    analysis_data: dict,
    job_id: str | None = None,
) -> dict:
    """
    创建一条独立的结构化需求分析记录。

    规则：
    1. 项目必须存在且处于 active 状态。
    2. 文档必须属于该项目且未被逻辑删除。
    3. 每次分析创建新的记录，不覆盖旧记录。
    4. analysis_data 使用 JSON 保存。
    5. 传入 job_id 时，分析结果写入与任务完成状态在同一事务中提交。
    """

    module = module.strip()
    summary = summary.strip()

    if not isinstance(analysis_data, dict):
        raise TypeError("analysis_data 必须是 dict 类型")

    analysis_json = json.dumps(
        analysis_data,
        ensure_ascii=False
    )

    analysis_id = str(uuid.uuid4())

    with get_connection(write=True) as conn:

        # 检查项目是否存在且未归档
        project = conn.execute(
            """
            SELECT id, status
            FROM projects
            WHERE id = ?
            """,
            (project_id,)
        ).fetchone()

        if project is None:
            raise ValueError("所属游戏项目不存在")

        if project["status"] != "active":
            raise ValueError("已归档项目不能创建新的需求分析")

        # 检查文档是否属于当前项目且未删除
        document = conn.execute(
            """
            SELECT id, project_id, is_deleted
            FROM documents
            WHERE id = ?
            """,
            (document_id,)
        ).fetchone()

        if document is None:
            raise ValueError("策划文档不存在")

        if document["project_id"] != project_id:
            raise ValueError("策划文档不属于当前游戏项目")

        if document["is_deleted"]:
            raise ValueError("已删除的策划文档不能创建新的需求分析")

        conn.execute(
            """
            INSERT INTO requirement_analyses (
                id,
                project_id,
                document_id,
                module,
                summary,
                analysis_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                project_id,
                document_id,
                module,
                summary,
                analysis_json,
            )
        )

        # 将分析结果与任务完成状态放在同一事务中提交，
        # 避免出现结果已保存但任务仍处于 running 的状态不一致。
        if job_id:
            cursor = conn.execute(
                """
                UPDATE requirement_analysis_jobs
                SET status = 'completed',
                    error_message = '',
                    updated_at = CURRENT_TIMESTAMP,
                    completed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                  AND status = 'running'
                  AND document_id = ?
                  AND project_id = ?
                """,
                (job_id, document_id, project_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("分析任务不存在或已结束，无法完成结果保存")

        row = conn.execute(
            """
            SELECT
                current_analysis.*,
                CASE WHEN NOT EXISTS (
                    SELECT 1
                    FROM requirement_analyses AS newer_analysis
                    WHERE newer_analysis.document_id = current_analysis.document_id
                      AND (
                          newer_analysis.created_at > current_analysis.created_at
                          OR (
                              newer_analysis.created_at = current_analysis.created_at
                              AND newer_analysis.rowid > current_analysis.rowid
                          )
                      )
                ) THEN 1 ELSE 0 END AS computed_is_active
            FROM requirement_analyses AS current_analysis
            WHERE current_analysis.id = ?
            """,
            (analysis_id,)
        ).fetchone()

    result = dict(row)
    result["analysis_data"] = json.loads(result["analysis_json"])
    result["is_active"] = True

    return result


def get_requirement_analysis(
    analysis_id: str
) -> dict | None:
    """
    根据 ID 查询需求分析记录。
    返回解析后的 JSON 数据。
    """

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                current_analysis.*,
                CASE WHEN NOT EXISTS (
                    SELECT 1
                    FROM requirement_analyses AS newer_analysis
                    WHERE newer_analysis.document_id = current_analysis.document_id
                      AND (
                          newer_analysis.created_at > current_analysis.created_at
                          OR (
                              newer_analysis.created_at = current_analysis.created_at
                              AND newer_analysis.rowid > current_analysis.rowid
                          )
                      )
                ) THEN 1 ELSE 0 END AS computed_is_active
            FROM requirement_analyses AS current_analysis
            WHERE current_analysis.id = ?
            """,
            (analysis_id,)
        ).fetchone()

    if row is None:
        return None

    result = dict(row)
    result["analysis_data"] = json.loads(result["analysis_json"])
    result["is_active"] = bool(result.pop("computed_is_active"))

    return result


def list_requirement_analyses(
    project_id: str,
    document_id: str | None = None,
) -> list[dict]:
    """
    查询项目下的需求分析历史。

    可选按策划文档 ID 筛选。
    默认按创建时间倒序排列。
    """

    sql = """
        SELECT *
        FROM requirement_analyses
        WHERE project_id = ?
    """

    params = [project_id]

    if document_id is not None:
        sql += " AND document_id = ?"
        params.append(document_id)

    sql += " ORDER BY created_at DESC, rowid DESC"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    results = []
    latest_analysis_documents = set()

    # 每个需求文档版本仅以最新创建的分析记录作为当前有效分析。
    # rowid 用于在 created_at 精度相同的情况下保证后写入的记录优先。
    for row in rows:
        item = dict(row)
        item["analysis_data"] = json.loads(item["analysis_json"])
        document_key = str(item.get("document_id") or "")
        item["is_active"] = document_key not in latest_analysis_documents
        if item["is_active"]:
            latest_analysis_documents.add(document_key)
        results.append(item)

    return results
