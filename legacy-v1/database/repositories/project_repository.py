
import uuid

from database.connection import get_connection


def create_project(name: str, description: str = "") -> dict:
    """
    创建游戏项目。

    返回创建后的项目数据。
    """

    name = name.strip()

    if not name:
        raise ValueError("项目名称不能为空")

    project_id = str(uuid.uuid4())

    with get_connection(write=True) as conn:
        conn.execute(
            """
            INSERT INTO projects (
                id,
                name,
                description
            )
            VALUES (?, ?, ?)
            """,
            (project_id, name, description.strip())
        )

        row = conn.execute(
            """
            SELECT *
            FROM projects
            WHERE id = ?
            """,
            (project_id,)
        ).fetchone()

    return dict(row)


def get_project(project_id: str) -> dict | None:
    """
    根据项目 ID 查询项目。
    """

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM projects
            WHERE id = ?
            """,
            (project_id,)
        ).fetchone()

    return dict(row) if row else None


def list_projects(include_archived: bool = False) -> list[dict]:
    """
    查询项目列表。

    默认只返回未归档项目。
    include_archived=True 时返回全部项目。
    """

    with get_connection() as conn:

        project_activity_cte = """
            WITH project_activity AS (
                SELECT project_id, MAX(activity_at) AS latest_activity_at
                FROM (
                    -- 项目基本信息变更时间，同时作为没有资产活动时的兜底时间。
                    SELECT id AS project_id, updated_at AS activity_at
                    FROM projects
                    UNION ALL

                    -- 需求文档上传新版本、删除或恢复前的记录时间。
                    SELECT project_id, created_at AS activity_at
                    FROM documents
                    UNION ALL
                    SELECT project_id, deleted_at AS activity_at
                    FROM documents
                    WHERE deleted_at IS NOT NULL

                    -- 需求分析执行及分析结果。
                    UNION ALL
                    SELECT project_id, created_at AS activity_at
                    FROM requirement_analysis_jobs
                    UNION ALL
                    SELECT project_id, updated_at AS activity_at
                    FROM requirement_analysis_jobs
                    UNION ALL
                    SELECT project_id, completed_at AS activity_at
                    FROM requirement_analysis_jobs
                    WHERE completed_at IS NOT NULL
                    UNION ALL
                    SELECT project_id, created_at AS activity_at
                    FROM requirement_analyses
                    UNION ALL
                    SELECT ra.project_id, qar.created_at AS activity_at
                    FROM requirement_analysis_question_resolutions AS qar
                    JOIN requirement_analyses AS ra ON ra.id = qar.analysis_id
                    UNION ALL
                    SELECT ra.project_id, qar.updated_at AS activity_at
                    FROM requirement_analysis_question_resolutions AS qar
                    JOIN requirement_analyses AS ra ON ra.id = qar.analysis_id

                    -- 测试点生成批次、测试点编辑及操作历史。
                    UNION ALL
                    SELECT project_id, generated_at AS activity_at
                    FROM generation_batches
                    UNION ALL
                    SELECT project_id, created_at AS activity_at
                    FROM generation_batches
                    UNION ALL
                    SELECT gb.project_id, tp.created_at AS activity_at
                    FROM test_points AS tp
                    JOIN generation_batches AS gb ON gb.id = tp.batch_id
                    UNION ALL
                    SELECT gb.project_id, tp.updated_at AS activity_at
                    FROM test_points AS tp
                    JOIN generation_batches AS gb ON gb.id = tp.batch_id
                    UNION ALL
                    SELECT gb.project_id, tp.deleted_at AS activity_at
                    FROM test_points AS tp
                    JOIN generation_batches AS gb ON gb.id = tp.batch_id
                    WHERE tp.deleted_at IS NOT NULL
                    UNION ALL
                    SELECT gb.project_id, tph.created_at AS activity_at
                    FROM test_point_history AS tph
                    JOIN generation_batches AS gb ON gb.id = tph.batch_id

                    -- 测试用例生成批次及用例内容变更。
                    UNION ALL
                    SELECT project_id, created_at AS activity_at
                    FROM test_case_generation_batches
                    UNION ALL
                    SELECT project_id, started_at AS activity_at
                    FROM test_case_generation_batches
                    WHERE started_at IS NOT NULL
                    UNION ALL
                    SELECT project_id, completed_at AS activity_at
                    FROM test_case_generation_batches
                    WHERE completed_at IS NOT NULL
                    UNION ALL
                    SELECT tcb.project_id, tbp.created_at AS activity_at
                    FROM test_case_generation_batch_points AS tbp
                    JOIN test_case_generation_batches AS tcb ON tcb.id = tbp.batch_id
                    UNION ALL
                    SELECT tcb.project_id, tcc.created_at AS activity_at
                    FROM test_case_candidates AS tcc
                    JOIN test_case_generation_batches AS tcb ON tcb.id = tcc.batch_id
                    UNION ALL
                    SELECT tcb.project_id, tcc.updated_at AS activity_at
                    FROM test_case_candidates AS tcc
                    JOIN test_case_generation_batches AS tcb ON tcb.id = tcc.batch_id
                    UNION ALL
                    SELECT tcb.project_id, tcv.created_at AS activity_at
                    FROM test_case_candidate_versions AS tcv
                    JOIN test_case_candidates AS tcc ON tcc.id = tcv.candidate_id
                    JOIN test_case_generation_batches AS tcb ON tcb.id = tcc.batch_id
                    UNION ALL
                    SELECT tcb.project_id, tvr.created_at AS activity_at
                    FROM test_case_validation_records AS tvr
                    JOIN test_case_candidates AS tcc ON tcc.id = tvr.candidate_id
                    JOIN test_case_generation_batches AS tcb ON tcb.id = tcc.batch_id
                    UNION ALL
                    SELECT tcb.project_id, trr.created_at AS activity_at
                    FROM test_case_reviewer_records AS trr
                    JOIN test_case_candidates AS tcc ON tcc.id = trr.candidate_id
                    JOIN test_case_generation_batches AS tcb ON tcb.id = tcc.batch_id
                    UNION ALL
                    SELECT tcb.project_id, tmr.created_at AS activity_at
                    FROM test_case_manual_reviews AS tmr
                    JOIN test_case_candidates AS tcc ON tcc.id = tmr.candidate_id
                    JOIN test_case_generation_batches AS tcb ON tcb.id = tcc.batch_id
                    UNION ALL
                    SELECT tcb.project_id, trc.confirmed_at AS activity_at
                    FROM test_case_reviewer_confirmations AS trc
                    JOIN test_case_generation_batches AS tcb ON tcb.id = (
                        SELECT tcc.batch_id
                        FROM test_case_candidates AS tcc
                        WHERE tcc.id = trc.candidate_id
                    )
                ) AS activity_events
                WHERE activity_at IS NOT NULL
                GROUP BY project_id
            )
        """

        if include_archived:
            rows = conn.execute(
                project_activity_cte + """
                SELECT
                    projects.*,
                    COALESCE(
                        project_activity.latest_activity_at,
                        projects.updated_at
                    ) AS activity_updated_at
                FROM projects
                LEFT JOIN project_activity
                    ON project_activity.project_id = projects.id
                ORDER BY activity_updated_at DESC
                """
            ).fetchall()

        else:
            rows = conn.execute(
                project_activity_cte + """
                SELECT
                    projects.*,
                    COALESCE(
                        project_activity.latest_activity_at,
                        projects.updated_at
                    ) AS activity_updated_at
                FROM projects
                LEFT JOIN project_activity
                    ON project_activity.project_id = projects.id
                WHERE projects.status = 'active'
                ORDER BY activity_updated_at DESC
                """
            ).fetchall()

    return [dict(row) for row in rows]


def update_project(
    project_id: str,
    name: str | None = None,
    description: str | None = None
) -> bool:
    """
    修改项目名称或描述。

    返回是否成功修改。
    """

    if name is None and description is None:
        raise ValueError("至少需要提供一个待修改字段")

    updates = []
    values = []

    if name is not None:

        name = name.strip()

        if not name:
            raise ValueError("项目名称不能为空")

        updates.append("name = ?")
        values.append(name)

    if description is not None:
        updates.append("description = ?")
        values.append(description.strip())

    updates.append("updated_at = CURRENT_TIMESTAMP")

    values.append(project_id)

    sql = f"""
        UPDATE projects
        SET {", ".join(updates)}
        WHERE id = ?
    """

    with get_connection(write=True) as conn:
        cursor = conn.execute(sql, values)

    return cursor.rowcount > 0


def archive_project(project_id: str) -> bool:
    """
    归档项目。

    归档后保留项目及关联历史数据。
    """

    with get_connection(write=True) as conn:
        cursor = conn.execute(
            """
            UPDATE projects
            SET
                status = 'archived',
                archived_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'active'
            """,
            (project_id,)
        )

    return cursor.rowcount > 0


def restore_project(project_id: str) -> bool:
    """
    恢复已归档项目。
    """

    with get_connection(write=True) as conn:
        cursor = conn.execute(
            """
            UPDATE projects
            SET
                status = 'active',
                archived_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'archived'
            """,
            (project_id,)
        )

    return cursor.rowcount > 0
