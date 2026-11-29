from database.connection import get_connection


VALID_RESOLUTION_STATUSES = {"pending", "confirmed", "modified"}


def list_question_resolutions(analysis_id: str) -> dict:
    """查询指定需求分析记录下的人工确认结果，以 question_id 为键。"""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT question_id, status, resolution, comment, updated_at
            FROM requirement_analysis_question_resolutions
            WHERE analysis_id = ?
            """,
            (analysis_id,),
        ).fetchall()

    return {str(row["question_id"]): dict(row) for row in rows}


def save_question_resolution(
    analysis_id: str,
    question_id: str,
    status: str,
    resolution: str = "",
    comment: str = "",
) -> dict:
    """保存待确认点的人工确认结果，不修改 requirement_analyses.analysis_json。"""
    if status not in VALID_RESOLUTION_STATUSES:
        raise ValueError("不支持的待确认点处理状态。")

    analysis_id = str(analysis_id or "").strip()
    question_id = str(question_id or "").strip()
    resolution = str(resolution or "").strip()
    comment = str(comment or "").strip()

    if not analysis_id or not question_id:
        raise ValueError("缺少需求分析记录或待确认点标识。")
    if status in {"confirmed", "modified"} and not resolution:
        raise ValueError("确认内容不能为空。")

    with get_connection(write=True) as conn:
        analysis = conn.execute(
            "SELECT id FROM requirement_analyses WHERE id = ?",
            (analysis_id,),
        ).fetchone()
        if analysis is None:
            raise ValueError("关联的需求分析记录不存在。")

        conn.execute(
            """
            INSERT INTO requirement_analysis_question_resolutions (
                id, analysis_id, question_id, status, resolution, comment
            )
            VALUES (
                lower(hex(randomblob(16))), ?, ?, ?, ?, ?
            )
            ON CONFLICT(analysis_id, question_id) DO UPDATE SET
                status = excluded.status,
                resolution = excluded.resolution,
                comment = excluded.comment,
                updated_at = CURRENT_TIMESTAMP
            """,
            (analysis_id, question_id, status, resolution, comment),
        )

        row = conn.execute(
            """
            SELECT question_id, status, resolution, comment, updated_at
            FROM requirement_analysis_question_resolutions
            WHERE analysis_id = ? AND question_id = ?
            """,
            (analysis_id, question_id),
        ).fetchone()

    return dict(row)
