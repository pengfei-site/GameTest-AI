import hashlib
import json

from database.connection import get_connection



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


def list_pending_open_questions(analysis_id: str, open_questions: list) -> list:
    """返回尚未填写确认内容的待确认问题，与需求详情页的问题 ID 规则保持一致。"""
    resolutions = list_question_resolutions(analysis_id)
    pending_questions = []

    for item in open_questions or []:
        if isinstance(item, dict):
            question_id = item.get("question_id") or item.get("id")
        else:
            question_id = None

        if not question_id:
            serialized = json.dumps(
                item,
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
            question_id = hashlib.sha256(
                serialized.encode("utf-8")
            ).hexdigest()[:24]

        resolution = str(
            resolutions.get(str(question_id), {}).get("resolution") or ""
        ).strip()
        if not resolution:
            pending_questions.append(item)

    return pending_questions


def save_question_resolution(
    analysis_id: str,
    question_id: str,
    resolution: str = "",
    comment: str = "",
) -> dict:
    """保存待确认点确认内容；状态由确认内容是否为空自动决定。"""

    analysis_id = str(analysis_id or "").strip()
    question_id = str(question_id or "").strip()
    resolution = str(resolution or "").strip()
    comment = str(comment or "").strip()
    status = "confirmed" if resolution else "pending"

    if not analysis_id or not question_id:
        raise ValueError("缺少需求分析记录或待确认点标识。")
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
