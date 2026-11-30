
import html
import streamlit as st
from pydantic import ValidationError

from components.header import render_header

from database.repositories.project_repository import list_projects

from database.repositories.document_repository import list_documents
from database.repositories.requirement_repository import list_requirement_analyses

from database.repositories.test_point_repository import (
    get_test_point,
    list_test_points_by_document_version,
    soft_delete_test_point,
    restore_test_point,
)

from core.schemas import TestPointEditableContent
from core.time_utils import format_local_datetime
from core.testpoint_edit_service import edit_test_point
from database.repositories.generation_batch_repository import (
    get_generation_batch,
    list_generation_batches,
)
from core.testpoint_generation_service import run_testpoint_generation

from core.testpoint_review_service import (
    MANUAL_REVIEW_ENABLED,
    approve_test_point,
    reject_test_point,
    batch_approve_test_points,
    batch_reject_test_points,
)

# ============================================================
# 页面样式
# ============================================================

# 页面样式由 styles/pages/test-point-detail.css 统一管理。

# ============================================================
# 页面 Header
# ============================================================

render_header(
    title="测试点详情",
    description="按需求文档版本统一查看和维护 AI 生成的测试点，支持人工编辑、单条审核和批量审核。",
    breadcrumb=["工作空间", "测试点中心", "测试点详情"],
)

# ============================================================
# 操作成功反馈
# ============================================================

review_success_message = st.session_state.pop(
    "test_point_review_success_message",
    None,
)

if review_success_message:
    st.success(review_success_message)

if st.session_state.pop("test_point_edit_success", False):
    st.toast(
        "测试点编辑成功，修改历史已保存。"
        "人工审核状态已重置为 pending，AI 审核状态保持不变。",
        icon="✅",
    )

delete_success_message = st.session_state.pop(
    "test_point_delete_success_message",
    None,
)
if delete_success_message:
    st.toast(delete_success_message, icon="✅")

restore_success_message = st.session_state.pop(
    "test_point_restore_success_message",
    None,
)
if restore_success_message:
    st.toast(restore_success_message, icon="✅")

# ============================================================
# 通用函数
# ============================================================

def format_project(project):
    name = (
        project.get("project_name")
        or project.get("name")
        or "未命名项目"
    )

    return f"{name}（{project.get('id', '')}）"

def format_batch(batch):
    return (
        f"{format_local_datetime(batch.get('generated_at'))} | "
        f"{batch.get('id', '')}"
    )

def format_test_point(point):
    point_id = (
        point.get("point_id")
        or point.get("id")
        or "未知编号"
    )

    return (
        f"{point_id} | "
        f"人工审核：{point.get('manual_review_status', '未知')} | "
        f"AI审核：{point.get('ai_review_status', '未知')}"
    )

def get_point_title(point):
    content = point.get("current_content") or {}

    if isinstance(content, dict):
        return (
            content.get("title")
            or content.get("name")
            or content.get("description")
            or "未命名测试点"
        )

    return "测试点内容"

def render_test_point_meta_cards(point):
    """紧凑展示测试点基本信息与审核信息。"""

    def safe_text(value, fallback="暂无"):
        if value is None or not str(value).strip():
            return fallback
        return html.escape(str(value))

    def status_pill(value):
        raw = str(value or "").strip()
        labels = {
            "pending": "待审核",
            "approved": "已通过",
            "rejected": "已驳回",
        }
        css_class = {
            "pending": "pending",
            "approved": "approved",
            "rejected": "rejected",
        }.get(raw, "neutral")
        label = labels.get(raw, raw or "未知")
        return (
            f'<span class="tp-meta-status {css_class}">'
            f'{html.escape(label)}</span>'
        )

    basic_items = [
        ("内部 ID", point.get("id")),
        ("测试点编号", point.get("point_id")),
        ("所属批次", point.get("batch_id")),
        ("创建时间", format_local_datetime(point.get("created_at"))),
        ("更新时间", format_local_datetime(point.get("updated_at"))),
    ]
    basic_html = "".join(
        f'<div class="tp-meta-item">'
        f'<div class="tp-meta-label">{label}</div>'
        f'<div class="tp-meta-value">{safe_text(value)}</div>'
        f'</div>'
        for label, value in basic_items
    )

    comment = safe_text(point.get("manual_comment"))
    reviewed_at = safe_text(
        format_local_datetime(point.get("reviewed_at"))
    )
    ai_status = status_pill(point.get("ai_review_status"))
    manual_status = status_pill(point.get("manual_review_status"))

    st.html(f"""
    <div class="tp-meta-card">
        <div class="tp-meta-card-title">基本信息</div>
        <div class="tp-meta-grid">{basic_html}</div>
    </div>
    """)
    st.html(f"""
    <div class="tp-meta-card">
        <div class="tp-meta-card-title">审核信息</div>
        <div class="tp-meta-status-row">
            <div class="tp-meta-status-block">
                <div class="tp-meta-label">AI 审核状态</div>
                {ai_status}
            </div>
            <div class="tp-meta-status-block">
                <div class="tp-meta-label">人工审核状态</div>
                {manual_status}
            </div>
        </div>
        <div class="tp-meta-review-detail">
            <div class="tp-meta-label">人工审核意见 / 驳回原因</div>
            <div class="tp-meta-value">{comment}</div>
        </div>
        <div class="tp-meta-review-detail">
            <div class="tp-meta-label">审核时间</div>
            <div class="tp-meta-value">{reviewed_at}</div>
        </div>
    </div>
    """)

def calculate_statistics(points):
    """
    根据测试点实际记录计算统计数据。
    逻辑删除记录单独统计，不计入有效测试点总数。
    """

    statistics = {
        "total": 0,
        "pending": 0,
        "ai_needs_review": 0,
        "approved": 0,
        "rejected": 0,
        "other": 0,
        "deleted": 0,
    }

    for point in points:
        is_deleted = bool(point.get("is_deleted", 0))

        if is_deleted:
            statistics["deleted"] += 1
            continue

        statistics["total"] += 1

        if point.get("ai_review_status") == "needs_review":
            statistics["ai_needs_review"] += 1

        status = point.get("manual_review_status")

        if status == "pending":
            statistics["pending"] += 1

        elif status == "approved":
            statistics["approved"] += 1

        elif status == "rejected":
            statistics["rejected"] += 1

        else:
            statistics["other"] += 1

    return statistics

@st.dialog("确认逻辑删除测试点", width="small")
def render_delete_test_point_dialog(test_point_id, point_label):
    """确认后执行逻辑删除，并由 Repository 同步写入操作历史。"""

    st.warning(
        f"确定要逻辑删除测试点「{point_label}」吗？"
        "删除后该测试点将从默认列表中隐藏，但记录和操作历史会保留。"
    )

    if st.button(
        "确认删除",
        key=f"confirm_delete_test_point_{test_point_id}",
        type="primary",
        width="stretch",
    ):
        try:
            soft_delete_test_point(test_point_id)
        except Exception as exc:
            st.error(f"逻辑删除测试点失败：{exc}")
            return

        st.session_state["test_point_delete_success_message"] = (
            f"测试点 {point_label} 已逻辑删除，操作历史已保存。"
        )
        st.rerun()


@st.dialog("确认恢复测试点", width="small")
def render_restore_test_point_dialog(test_point_id, point_label):
    """确认后恢复已逻辑删除的测试点，并由 Repository 同步写入操作历史。"""

    st.warning(
        f"确定要恢复测试点「{point_label}」吗？"
        "恢复后该测试点将重新出现在默认列表中，并保留原有内容和审核状态。"
    )

    if st.button(
        "确认恢复",
        key=f"confirm_restore_test_point_{test_point_id}",
        type="primary",
        width="stretch",
    ):
        try:
            restore_test_point(test_point_id)
        except Exception as exc:
            st.error(f"恢复测试点失败：{exc}")
            return

        st.session_state["test_point_restore_success_message"] = (
            f"测试点 {point_label} 已恢复，操作历史已保存。"
        )
        st.rerun()


# ============================================================
# 测试点编辑
# ============================================================

def render_edit_form(test_point):
    """
    渲染测试点编辑表单。
    只允许修改 TestPointEditableContent 中定义的七个字段。
    """

    if test_point.get("is_deleted"):
        st.warning("该测试点已逻辑删除，不能直接编辑，请先恢复。")
        return

    current_content = test_point.get("current_content")

    if not isinstance(current_content, dict):
        st.error(
            "当前测试点内容不是有效的结构化对象，"
            "暂时无法进行编辑。"
        )
        return

    category_options = [
        "positive",
        "negative",
        "boundary",
        "exception",
        "state",
        "data",
    ]

    priority_options = [
        "P0",
        "P1",
        "P2",
        "P3",
    ]

    current_category = current_content.get("category")
    current_priority = current_content.get("priority")

    if current_category not in category_options:
        st.error(
            f"当前测试点类型不符合编辑规则：{current_category}"
        )
        return

    if current_priority not in priority_options:
        st.error(
            f"当前测试点优先级不符合编辑规则：{current_priority}"
        )
        return

    # 使用普通控件而非 st.form，使字段变化后能够即时重新计算保存按钮状态。
    # 需求编号为只读字段，不参与编辑内容的变更提交。
    field_defaults = {
        "category": current_category,
        "title": current_content.get("title", ""),
        "test_objective": current_content.get("test_objective", ""),
        "coverage_description": current_content.get("coverage_description", ""),
        "priority": current_priority,
        "source_rule": current_content.get("source_rule", ""),
    }
    state_prefix = f"edit_test_point_{test_point['id']}"
    baseline_key = f"{state_prefix}_baseline"

    if st.session_state.get(baseline_key) != field_defaults:
        st.session_state[baseline_key] = field_defaults.copy()
        for field_name, field_value in field_defaults.items():
            st.session_state[f"{state_prefix}_{field_name}"] = field_value

    st.text_input(
        "测试点编号（不可修改）",
        value=str(test_point.get("point_id", "")),
        disabled=True,
    )

    st.text_input(
        "需求编号",
        value=str(current_content.get("requirement_id", "")),
        disabled=True,
    )

    edit_category = st.selectbox(
        "测试点类型",
        options=category_options,
        format_func=lambda value: {
            "positive": "正向测试",
            "negative": "反向测试",
            "boundary": "边界测试",
            "exception": "异常测试",
            "state": "状态测试",
            "data": "数据测试",
        }.get(value, value),
        key=f"{state_prefix}_category",
    )

    edit_title = st.text_input(
        "测试点标题",
        key=f"{state_prefix}_title",
    )

    edit_objective = st.text_area(
        "测试目标",
        height=100,
        key=f"{state_prefix}_test_objective",
    )

    edit_coverage = st.text_area(
        "覆盖描述",
        height=120,
        key=f"{state_prefix}_coverage_description",
    )

    edit_priority = st.selectbox(
        "优先级",
        options=priority_options,
        key=f"{state_prefix}_priority",
    )

    edit_source_rule = st.text_area(
        "来源规则",
        height=120,
        key=f"{state_prefix}_source_rule",
    )

    updated_values = {
        "category": edit_category,
        "title": edit_title,
        "test_objective": edit_objective,
        "coverage_description": edit_coverage,
        "priority": edit_priority,
        "source_rule": edit_source_rule,
    }
    has_changes = updated_values != field_defaults

    if st.button(
        "保存",
        type="primary",
        width="stretch",
        disabled=not has_changes,
        key=f"{state_prefix}_save",
    ):
        try:
            updated_content = TestPointEditableContent(
                requirement_id=current_content.get("requirement_id", ""),
                category=edit_category,
                title=edit_title,
                test_objective=edit_objective,
                coverage_description=edit_coverage,
                priority=edit_priority,
                source_rule=edit_source_rule,
            )

            result = edit_test_point(
                test_point["id"],
                updated_content,
            )

            if result.get("success"):
                st.session_state[
                    "test_point_edit_success"
                ] = True

                st.rerun()

            else:
                st.error("测试点编辑未成功，请检查服务返回结果。")

        except ValidationError as exc:
            st.error("编辑内容校验失败：")

            for error in exc.errors():
                field_name = ".".join(
                    str(item) for item in error["loc"]
                )

                st.write(
                    f"- {field_name}: {error['msg']}"
                )

        except (ValueError, TypeError, RuntimeError) as exc:
            st.error(f"测试点编辑失败：{exc}")

@st.dialog("人工编辑测试点", width="large")
def render_edit_dialog(test_point):
    """在弹窗中复用现有的人工编辑表单。"""
    st.caption(
        f"测试点编号：{test_point.get('point_id') or test_point.get('id')}"
    )
    render_edit_form(test_point)

# ============================================================
# 单条人工审核
# ============================================================

def render_single_review_actions(test_point):
    """
    渲染单条人工审核操作。
    AI 审核状态仅展示为参考，不作为人工审核的限制条件。
    """

    if not MANUAL_REVIEW_ENABLED:
        st.info("人工审核流程已暂时关闭。")
        return

    if test_point.get("is_deleted"):
        st.info("已逻辑删除的测试点不能进行人工审核。")
        return

    if test_point.get("manual_review_status") != "pending":
        st.info("该测试点当前不是 pending 状态，无需重复审核。")
        return

    st.subheader("人工审核")

    comment = st.text_input(
        "通过意见（可选）",
        key=f"single_review_comment_{test_point['id']}",
    )

    if st.button(
        "审核通过",
        key=f"approve_test_point_{test_point['id']}",
        type="primary",
        width="stretch",
    ):
        try:
            result = approve_test_point(
                test_point["id"],
                comment,
            )

            if result.get("success"):
                st.session_state[
                    "test_point_review_success_message"
                ] = "测试点人工审核通过。"

                st.rerun()

            else:
                st.error("审核未成功，请检查审核服务返回结果。")

        except Exception as exc:
            st.error(f"测试点审核失败：{exc}")

    reason = st.text_area(
        "驳回原因（必填）",
        key=f"single_review_reject_reason_{test_point['id']}",
    )

    if st.button(
        "驳回测试点",
        key=f"reject_test_point_{test_point['id']}",
        width="stretch",
    ):
        if not reason.strip():
            st.error("驳回原因不能为空。")

        else:
            try:
                result = reject_test_point(
                    test_point["id"],
                    reason,
                )

                if result.get("success"):
                    st.session_state[
                        "test_point_review_success_message"
                    ] = "测试点已驳回，审核历史已保存。"

                    st.rerun()

                else:
                    st.error("驳回未成功，请检查审核服务返回结果。")

            except Exception as exc:
                st.error(f"测试点驳回失败：{exc}")

# ============================================================
# 批量人工审核
# ============================================================

def render_batch_review_actions(batch_points, batch_id):
    """
    从当前批次全部记录中筛选可审核对象。
    不受列表当前的状态筛选影响。
    """

    if not MANUAL_REVIEW_ENABLED:
        st.info("人工审核流程已暂时关闭。")
        return

    pending_points = [
        point
        for point in batch_points
        if not point.get("is_deleted")
        and point.get("manual_review_status") == "pending"
    ]

    st.subheader("批量人工审核")

    if not pending_points:
        st.info("当前批次没有可批量审核的 pending 测试点。")
        return

    point_options = {
        point["id"]: point
        for point in pending_points
        if point.get("id")
    }

    selected_ids = st.multiselect(
        "选择待审核测试点",
        options=list(point_options.keys()),
        format_func=lambda point_id: format_test_point(
            point_options[point_id]
        ),
        key=f"batch_review_selection_{batch_id}",
    )

    approve_comment = st.text_input(
        "批量通过意见（可选）",
        key=f"batch_review_approve_comment_{batch_id}",
    )

    if st.button(
        "批量通过",
        key=f"batch_approve_test_points_{batch_id}",
        type="primary",
        width="stretch",
    ):
        if not selected_ids:
            st.error("请至少选择一条待审核测试点。")

        else:
            try:
                result = batch_approve_test_points(
                    selected_ids,
                    approve_comment,
                )

                if result.get("success"):
                    st.session_state[
                        "test_point_review_success_message"
                    ] = (
                        f"批量审核通过成功，共处理 "
                        f"{result.get('count', len(selected_ids))} 条测试点。"
                    )

                    st.rerun()

                else:
                    st.error("批量通过未成功，请检查审核服务返回结果。")

            except Exception as exc:
                st.error(f"批量审核失败：{exc}")

    reject_reason = st.text_area(
        "批量驳回原因（必填）",
        key=f"batch_review_reject_reason_{batch_id}",
    )

    if st.button(
        "批量驳回",
        key=f"batch_reject_test_points_{batch_id}",
        width="stretch",
    ):
        if not selected_ids:
            st.error("请至少选择一条待审核测试点。")

        elif not reject_reason.strip():
            st.error("批量驳回原因不能为空。")

        else:
            try:
                result = batch_reject_test_points(
                    selected_ids,
                    reject_reason,
                )

                if result.get("success"):
                    st.session_state[
                        "test_point_review_success_message"
                    ] = (
                        f"批量驳回成功，共处理 "
                        f"{result.get('count', len(selected_ids))} 条测试点。"
                    )

                    st.rerun()

                else:
                    st.error("批量驳回未成功，请检查审核服务返回结果。")

            except Exception as exc:
                st.error(f"批量审核失败：{exc}")

# ============================================================
# 1. 项目、需求文档及版本选择
# ============================================================

# 定位信息写入 URL，确保浏览器刷新或重新打开页面后仍能恢复原项目、
# 需求版本及分析记录范围；兼容旧入口通过 session_state 传递的上下文。
navigation_context = st.session_state.get("test_point_context") or {}

query_project_id = str(st.query_params.get("tp_project_id") or "")
query_document_id = str(st.query_params.get("tp_document_id") or "")
query_analysis_id = str(st.query_params.get("tp_analysis_id") or "")
query_filter_by_analysis = st.query_params.get("tp_filter_by_analysis")

navigation_context = {
    "project_id": query_project_id or str(navigation_context.get("project_id") or ""),
    "document_id": query_document_id or str(navigation_context.get("document_id") or ""),
    "requirement_analysis_id": (
        query_analysis_id
        if query_analysis_id
        else str(navigation_context.get("requirement_analysis_id") or "")
    ),
    "filter_by_analysis": (
        str(query_filter_by_analysis).lower() in ("1", "true", "yes")
        if query_filter_by_analysis is not None
        else bool(navigation_context.get("filter_by_analysis"))
    ),
}

# 将旧入口传入的 session 上下文同步到 URL；之后刷新即可直接从 URL 恢复。
for query_key, context_key in (
    ("tp_project_id", "project_id"),
    ("tp_document_id", "document_id"),
    ("tp_analysis_id", "requirement_analysis_id"),
):
    context_value = str(navigation_context.get(context_key) or "")
    if context_value:
        st.query_params[query_key] = context_value
if navigation_context.get("filter_by_analysis"):
    st.query_params["tp_filter_by_analysis"] = "1"
elif "tp_filter_by_analysis" in st.query_params:
    del st.query_params["tp_filter_by_analysis"]

filter_by_analysis = bool(navigation_context.get("filter_by_analysis"))
requirement_analysis_id = str(
    navigation_context.get("requirement_analysis_id") or ""
)

try:
    projects = list_projects()
except Exception as exc:
    st.error(f"读取项目列表失败：{exc}")
    st.stop()

if not projects:
    st.warning("当前没有可用项目，请先创建项目。")
    st.stop()

project_options = {
    str(project["id"]): project
    for project in projects
}

context_project_id = str(navigation_context.get("project_id") or "")
if context_project_id in project_options:
    st.session_state["test_point_list_page_project"] = context_project_id

if st.session_state.get("test_point_list_page_project") not in project_options:
    st.session_state["test_point_list_page_project"] = next(iter(project_options))

# 保留当前查看范围摘要卡片，范围沿用页面状态或页面跳转上下文。
context_project_id = str(navigation_context.get("project_id") or "")
selected_project_id = (
    context_project_id
    if context_project_id in project_options
    else str(st.session_state.get("test_point_list_page_project") or "")
)
if selected_project_id not in project_options:
    selected_project_id = next(iter(project_options))
st.session_state["test_point_list_page_project"] = selected_project_id

selected_project = project_options[selected_project_id]

try:
    documents = list_documents(
        project_id=selected_project_id,
        include_deleted=True,
    )
except Exception as exc:
    st.error(f"读取需求文档失败：{exc}")
    st.stop()

if not documents:
    st.info("当前项目暂无需求文档，请先在需求中心创建或导入需求文档。")
    st.stop()

# 默认不展示已删除版本；若从需求详情页明确进入某个已删除版本，则保留该版本。
context_document_id = str(navigation_context.get("document_id") or "")
documents = [
    document for document in documents
    if not document.get("is_deleted")
    or str(document.get("id")) == context_document_id
]

documents_by_key = {}
for document in documents:
    document_key = str(document.get("document_key") or document.get("id"))
    documents_by_key.setdefault(document_key, []).append(document)

document_keys = list(documents_by_key.keys())
context_document = next(
    (
        document for document in documents
        if str(document.get("id")) == context_document_id
    ),
    None,
)
if context_document_id and not context_document:
    st.error("无法定位需求详情页选中的文档版本，请返回需求详情页重新进入。")
    st.stop()

document_key_widget = "test_point_list_page_document_key"
context_document_key = (
    str(context_document.get("document_key") or context_document.get("id"))
    if context_document else ""
)

selected_document_key = (
    context_document_key
    if context_document_key in documents_by_key
    else str(st.session_state.get(document_key_widget) or "")
)
if selected_document_key not in documents_by_key:
    selected_document_key = document_keys[0]
st.session_state[document_key_widget] = selected_document_key

version_options = {
    str(document["id"]): document
    for document in documents_by_key[selected_document_key]
}

# 当前需求没有有效版本时，不回退展示历史版本的测试点。
has_active_version = any(
    document.get("is_active")
    for document in version_options.values()
)
if not has_active_version:
    st.info("当前无有效需求分析记录的测试点可查看。")
    st.stop()

version_widget_key = (
    f"test_point_list_page_version_{selected_project_id}_{selected_document_key}"
)
saved_version_id = (
    context_document_id
    if context_document_id in version_options
    else str(st.session_state.get(version_widget_key) or "")
)
if saved_version_id not in version_options:
    active_version_id = next(
        (
            document_id for document_id, document in version_options.items()
            if document.get("is_active")
        ),
        None,
    )
    saved_version_id = active_version_id or next(iter(version_options))
selected_document_id = saved_version_id
st.session_state[version_widget_key] = selected_document_id

selected_document = version_options[selected_document_id]

project_name = html.escape(str(
    selected_project.get("project_name")
    or selected_project.get("name")
    or "未命名项目"
))
document_name = html.escape(str(
    selected_document.get("document_name") or "未命名文档"
))


# 当前需求版本的有效分析记录，用于测试点查询和生成。
try:
    current_analyses = list_requirement_analyses(
        project_id=selected_project_id,
        document_id=selected_document_id,
    )
except Exception as exc:
    st.error(f"读取当前需求版本的分析记录失败：{exc}")
    st.stop()

active_analysis = next(
    (item for item in current_analyses if item.get("is_active")),
    None,
)
active_analysis_id = str(active_analysis.get("id") or "") if active_analysis else ""

# ============================================================
# 2. 查询当前需求版本的全部测试点
# ============================================================

# 从需求详情等入口进入时，URL 可能保留旧分析记录 ID。
# 当前页面的生成入口使用有效分析记录，因此列表查询也应与之保持一致，
# 避免新批次已生成却被旧 analysis_id 过滤掉。
analysis_filter_id = (
    active_analysis_id
    if filter_by_analysis and active_analysis_id
    else requirement_analysis_id
)

try:
    if filter_by_analysis:
        all_document_points = (
            list_test_points_by_document_version(
                project_id=selected_project_id,
                document_id=selected_document_id,
                include_deleted=True,
                requirement_analysis_id=analysis_filter_id,
            )
            if analysis_filter_id
            else []
        )
    else:
        all_document_points = list_test_points_by_document_version(
            project_id=selected_project_id,
            document_id=selected_document_id,
            include_deleted=True,
        )
except Exception as exc:
    st.error(f"读取当前需求分析记录测试点失败：{exc}")
    st.stop()

# 批量审核服务要求同一次操作中的测试点属于同一个生成批次，
# 因此将当前需求版本的测试点按 batch_id 分组，分别提供批量审核入口。
document_batch_points = {}
for point in all_document_points:
    document_batch_points.setdefault(point.get("batch_id"), []).append(point)

# 查询当前需求版本下所有分析记录关联的生成批次，避免旧分析批次存在时重复显示生成入口。
current_generation_batches = []
for analysis in current_analyses:
    analysis_id = str(analysis.get("id") or "")
    if analysis_id:
        current_generation_batches.extend(
            list_generation_batches(
                project_id=selected_project_id,
                requirement_analysis_id=analysis_id,
            )
        )
batch_count = len({
    str(batch.get("id"))
    for batch in current_generation_batches
    if batch.get("id")
})
has_generation_batches = bool(current_generation_batches)

batch_filter_options = {}

# 先以生成批次记录构建筛选项，确保零条测试点的批次也能被选中。
batch_point_counts = {
    str(batch_id): len(batch_points)
    for batch_id, batch_points in document_batch_points.items()
    if batch_id not in (None, "")
}
for batch in current_generation_batches:
    batch_id = str(batch.get("id") or "")
    if not batch_id or batch_id in batch_filter_options.values():
        continue
    batch_label = f"批次 {batch_id}（{batch_point_counts.get(batch_id, 0)} 条）"
    batch_filter_options[batch_label] = batch_id

# 兼容没有关联生成批次的历史测试点。
for batch_id, batch_points in document_batch_points.items():
    batch_key = str(batch_id) if batch_id not in (None, "") else "__NO_BATCH__"
    if batch_key in batch_filter_options.values():
        continue
    batch_label = (
        "未关联批次"
        if batch_key == "__NO_BATCH__"
        else f"批次 {batch_key}（{len(batch_points)} 条）"
    )
    batch_filter_options[batch_label] = batch_key

# 当前版本暂无测试点时保留一个不可产生结果的占位选项，避免筛选控件无选项。
if not batch_filter_options:
    batch_filter_options = {"暂无批次": "__NO_BATCH__"}

batch_filter_widget_key = f"test_point_batch_filter_{selected_document_id}"
if st.session_state.get(batch_filter_widget_key) not in batch_filter_options:
    st.session_state.pop(batch_filter_widget_key, None)

# 生成成功后优先选中本次新建的批次，而不是沿用此前的筛选选择。
pending_batch_id_key = f"test_point_pending_batch_id_{selected_document_id}"
pending_batch_id = str(st.session_state.pop(pending_batch_id_key, "") or "")
if pending_batch_id:
    pending_batch_label = next(
        (
            label for label, batch_key in batch_filter_options.items()
            if batch_key == pending_batch_id
        ),
        None,
    )
    if pending_batch_label:
        st.session_state[batch_filter_widget_key] = pending_batch_label

# 卡片不再提供批次选择框，默认展示当前需求版本最新生成批次。
# 若刚完成生成，则优先展示本次新建批次。
default_batch_key = next(
    (
        batch_key
        for batch_key in batch_filter_options.values()
        if batch_key == pending_batch_id
    ),
    None,
)
if default_batch_key is None and current_generation_batches:
    latest_batch = max(
        current_generation_batches,
        key=lambda item: (
            str(item.get("generated_at") or ""),
            str(item.get("id") or ""),
        ),
    )
    default_batch_key = str(latest_batch.get("id") or "")
if default_batch_key is None:
    default_batch_key = next(iter(batch_filter_options.values()))

selected_batch_key = default_batch_key
selected_batch = (
    get_generation_batch(selected_batch_key)
    if selected_batch_key != "__NO_BATCH__"
    else None
)

with st.container(key="tp-scope-summary-card"):
    st.html(f"""
    <div class="tp-scope-summary-label">▤&nbsp;{document_name}</div>
    """)
    batch_id_label = html.escape(str(
        selected_batch.get("id") if selected_batch else "暂无"
    ))
    batch_generated_at = html.escape(str(
        format_local_datetime(selected_batch.get("generated_at"))
        if selected_batch else "暂无"
    ))
    st.html(f"""
    <div class="tp-scope-summary-value">所属项目：{project_name}　·　测试点批次：{batch_id_label}　·　生成时间：{batch_generated_at}　·　测试点批次数量：{batch_count} 个</div>
    """)
# 当前批次至少存在一条未逻辑删除的测试点，才允许进入测试用例详情。
has_valid_batch_points = any(
    (
        str(point.get("batch_id"))
        if point.get("batch_id") not in (None, "")
        else "__NO_BATCH__"
    ) == selected_batch_key
    and not bool(point.get("is_deleted", 0))
    for point in all_document_points
)

# 当前批次存在有效测试点时显示查看测试用例入口；无有效内容时仅显示文档标识。
if has_valid_batch_points:
    document_id_col, action_col = st.columns(
        [5, 1.3],
        vertical_alignment="center",
    )
    with document_id_col:
        st.caption(
            f"文档标识：{selected_document.get('document_key') or selected_document.get('id')}"
        )
    with action_col:
        source_point_batch_id = (
            ""
            if selected_batch_key == "__NO_BATCH__"
            else str(selected_batch_key)
        )
        st.page_link(
            "pages/08_测试用例详情.py",
            label="查看测试用例",
            icon=":material/list_alt:",
            width="stretch",
            query_params={
                "testcase_project_id": str(selected_project_id),
                "testcase_document_id": str(selected_document_id),
                "testcase_source_point_batch_id": source_point_batch_id,
            },
        )
else:
    st.caption(
        f"文档标识：{selected_document.get('document_key') or selected_document.get('id')}"
    )

# 无测试点生成批次时保留测试点生成入口。
generation_message = st.session_state.pop(
    "test_point_generation_success_message",
    None,
)
if generation_message:
    st.toast(generation_message, icon="✅")

@st.dialog(" ", width="small", dismissible=False)
def run_test_point_generation_dialog(
    project_id: str,
    document_id: str,
    requirement_analysis_id: str,
) -> None:
    """在居中弹窗中展示 AI 动效，并执行当前需求版本的测试点生成。"""
    st.html("""
    <div class="gt-ai-loading">
      <div class="gt-ai-orbit"><span class="gt-ai-brain">🧠</span></div>
      <div class="gt-ai-title">AI 正在生成测试点</div>
      <div class="gt-ai-desc">正在结合需求结构化分析结果，识别测试场景、拆解测试目标并生成测试点，请稍候...</div>
      <div class="gt-ai-dots"><span></span><span></span><span></span></div>
      <div class="gt-ai-note">生成过程中请勿重复提交 · 完成后将自动保存测试点</div>
    </div>
    """)

    try:
        generation_result = run_testpoint_generation(
            project_id=project_id,
            requirement_analysis_id=requirement_analysis_id,
        )
        st.session_state["test_point_generation_success_message"] = (
            f"测试点生成结果已成功保存。共生成 {generation_result.get('generated_count', 0)} 条，"
            f"成功保存 {generation_result.get('saved_count', 0)} 条。"
        )
        st.session_state[
            f"test_point_pending_batch_id_{document_id}"
        ] = str(generation_result.get("batch_id") or "")
        st.rerun()
    except Exception as exc:
        st.error(f"测试点生成失败：{exc}")
        st.caption("本次生成未能完成，请检查错误信息后重试。")


# 测试点生成入口统一放在空列表提示下方，避免与需求/批次信息混排。

selected_batch_points = [
    point for point in all_document_points
    if (
        str(point.get("batch_id"))
        if point.get("batch_id") not in (None, "")
        else "__NO_BATCH__"
    ) == selected_batch_key
]
statistics = calculate_statistics(selected_batch_points)

# ============================================================
# 5. 测试点列表搜索
# ============================================================

include_deleted_key = f"test_point_include_deleted_{selected_document_id}"
include_deleted = bool(st.session_state.get(include_deleted_key, False))
has_batch_points = any(
    (
        str(point.get("batch_id"))
        if point.get("batch_id") not in (None, "")
        else "__NO_BATCH__"
    ) == selected_batch_key
    for point in all_document_points
)

if has_batch_points:
    test_point_search = st.text_input(
        "搜索测试点",
        placeholder="搜索测试点编号或名称…",
        key=f"test_point_list_search_{selected_document_id}",
        label_visibility="collapsed",
        width="stretch",
    )
else:
    test_point_search = ""

try:
    if filter_by_analysis:
        test_points = (
            list_test_points_by_document_version(
                project_id=selected_project_id,
                document_id=selected_document_id,
                include_deleted=include_deleted,
                requirement_analysis_id=analysis_filter_id,
            )
            if analysis_filter_id
            else []
        )
    else:
        test_points = list_test_points_by_document_version(
            project_id=selected_project_id,
            document_id=selected_document_id,
            include_deleted=include_deleted,
        )
except Exception as exc:
    st.error(f"读取测试点列表失败：{exc}")
    st.stop()

search_text = test_point_search.strip().lower()
filtered_test_points = []
for point in test_points:
    point_content = point.get("current_content") or {}
    point_name = get_point_title(point)
    point_id_text = str(point.get("point_id") or point.get("id") or "")
    matches_search = (
        not search_text
        or search_text in point_id_text.lower()
        or search_text in str(point_name).lower()
    )
    point_batch_key = (
        str(point.get("batch_id"))
        if point.get("batch_id") not in (None, "")
        else "__NO_BATCH__"
    )
    matches_batch = point_batch_key == selected_batch_key
    if matches_search and matches_batch:
        filtered_test_points.append(point)

test_points = filtered_test_points

if MANUAL_REVIEW_ENABLED:
    for batch_id, batch_points in document_batch_points.items():
        batch_key = (
            str(batch_id) if batch_id not in (None, "") else "__NO_BATCH__"
        )
        if batch_key != selected_batch_key:
            continue
    
        pending_batch_points = [
            point for point in batch_points
            if not point.get("is_deleted")
            and point.get("manual_review_status") == "pending"
        ]
        if not pending_batch_points:
            continue
    
        with st.expander(
            f"批量人工审核 · 批次 {str(batch_id)[:8]}",
            expanded=False,
        ):
            render_batch_review_actions(
                batch_points,
                batch_id,
            )
    
if has_batch_points:
    statistics_cols = st.columns([10.8, 1.2], vertical_alignment="center")
    with statistics_cols[0]:
        st.caption(
            f"当前筛选结果：{len(test_points)} 条 | "
            f"已删除总数：{statistics['deleted']} 条"
        )
    with statistics_cols[1]:
        st.checkbox(
            "显示已删除",
            key=include_deleted_key,
        )

    if include_deleted:
        st.info("当前已开启逻辑删除记录展示。")

# ============================================================
# 6. 测试点列表展示
# ============================================================

if not test_points:
    st.info("当前需求记录尚未生成有效的测试点。请先核对当前的需求分析记录内容，确认无误后启动 AI 测试点生成流程。系统将根据当前版本内容生成测试点。")

    if not has_generation_batches:
        generation_confirm_key = (
            f"generate_test_points_confirmed_{selected_document_id}"
        )
        generation_confirmed = bool(
            st.session_state.get(generation_confirm_key, False)
        )
        if st.button(
            "开始 AI 测试点生成",
            key=f"generate_test_points_{selected_document_id}",
            type="primary",
            width="stretch",
            disabled=(
                not generation_confirmed
                or not active_analysis_id
                or selected_project.get("status") != "active"
            ),
            help=(
                "请先完成当前需求版本的结构化分析。"
                if not active_analysis_id
                else "归档项目不能生成新的测试点批次。"
                if selected_project.get("status") != "active"
                else "请先在下方勾选确认，再启动 AI 测试点生成。"
                if not generation_confirmed
                else None
            ),
        ):
            run_test_point_generation_dialog(
                project_id=selected_project_id,
                document_id=selected_document_id,
                requirement_analysis_id=active_analysis_id,
            )

        st.checkbox(
            "已核验当前需求分析记录内容，并确认以此版本启动 AI 测试点生成。",
            key=generation_confirm_key,
        )

else:
    # 使用透明按钮覆盖每条测试点的列表行，点击行内空白/内容区域展开或收起。
    # 页面样式由 styles/pages/test-point-detail.css 统一管理。

    # 表头与所有测试点行放在同一容器中，使用与需求列表相同的零间距布局。
    with st.container(key="tp-list-shell"):
        list_column_widths = [10, 14, 17, 17, 17, 25]
        header_cols = st.columns(list_column_widths, gap="small")
        for col, label in zip(
            header_cols,
            (
                "测试点编号",
                "测试点名称",
                "测试目标",
                "覆盖描述",
                "来源规则",
                "操作",
            ),
        ):
            with col:
                st.html(f'<div class="tp-list-header-cell">{label}</div>')

        for point in test_points:
            point_internal_id = point.get("id")
            point_id = html.escape(str(point.get("point_id") or "未知编号"))
            point_title = html.escape(str(get_point_title(point)))
            point_content = point.get("current_content") or {}
            if not isinstance(point_content, dict):
                point_content = {}

            objective_text = str(point_content.get("test_objective") or "").strip()
            coverage_text = str(point_content.get("coverage_description") or "").strip()
            source_rule_text = str(point_content.get("source_rule") or "").strip()

            objective_display = html.escape(objective_text or "暂无")
            coverage_display = html.escape(coverage_text or "暂无")
            source_rule_display = html.escape(source_rule_text or "暂无")
            objective_title = html.escape(objective_text or "暂无")
            coverage_title = html.escape(coverage_text or "暂无")
            source_rule_title = html.escape(source_rule_text or "暂无")

            is_deleted = bool(point.get("is_deleted"))

            with st.container(key=f"tp-list-row-{point_internal_id}"):
                row_cols = st.columns(list_column_widths, gap="small")
                with row_cols[0]:
                    st.html(
                        f'<div class="tp-list-row-cell tp-list-id-cell">{point_id}</div>'
                    )
                with row_cols[1]:
                    st.html(
                        f'<div class="tp-list-row-cell" title="{point_title}">'
                        f'{point_title}</div>'
                    )
                with row_cols[2]:
                    st.html(
                        f'<div class="tp-list-row-cell" title="{objective_title}">'
                        f'{objective_display}</div>'
                    )
                with row_cols[3]:
                    st.html(
                        f'<div class="tp-list-row-cell" title="{coverage_title}">'
                        f'{coverage_display}</div>'
                    )
                with row_cols[4]:
                    st.html(
                        f'<div class="tp-list-row-cell" title="{source_rule_title}">'
                        f'{source_rule_display}</div>'
                    )
                with row_cols[5]:
                    action_cols = st.columns(2, gap="small")
                    with action_cols[0]:
                        if is_deleted:
                            st.button(
                                "编辑",
                                key=f"edit_test_point_disabled_{point_internal_id}",
                                disabled=True,
                                type="primary",
                                width="stretch",
                                help="已逻辑删除的测试点不能直接编辑",
                            )
                        elif st.button(
                            "编辑",
                            key=f"open_edit_test_point_{point_internal_id}",
                            type="primary",
                            width="stretch",
                            help="编辑当前测试点",
                        ):
                            render_edit_dialog(point)
                    with action_cols[1]:
                        if is_deleted:
                            if st.button(
                                "恢复",
                                key=f"open_restore_test_point_{point_internal_id}",
                                type="primary",
                                width="stretch",
                                help="恢复当前已逻辑删除的测试点",
                            ):
                                render_restore_test_point_dialog(
                                    point_internal_id,
                                    point.get("point_id") or point_internal_id,
                                )
                        elif st.button(
                            "删除",
                            key=f"open_delete_test_point_{point_internal_id}",
                            type="primary",
                            width="stretch",
                            help="删除测试点：逻辑删除并保留记录和操作历史",
                        ):
                            render_delete_test_point_dialog(
                                point_internal_id,
                                point.get("point_id") or point_internal_id,
                            )

