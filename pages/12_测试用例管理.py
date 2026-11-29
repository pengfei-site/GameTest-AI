import html
from urllib.parse import quote

import streamlit as st
from components.header import render_header

from database.repositories.project_repository import list_projects
from database.repositories.document_repository import list_documents
from database.repositories.requirement_repository import list_requirement_analyses
from database.repositories.test_case_generation_batch_repository import list_generation_batches


def get_status_label(status):
    labels = {
        "pending": "待审核",
        "approved": "已通过",
        "rejected": "已驳回",
        "completed": "已完成",
        "running": "执行中",
        "failed": "失败",
        "passed": "通过",
        "needs_review": "需要复核",
        "confirmed_passed": "人工确认通过",
        "confirmed_issues": "人工确认有问题",
        "recheck_required": "要求重新复核",
    }
    return labels.get(status, status or "-")


def get_project_name(project):
    return (
        project.get("project_name")
        or project.get("name")
        or project.get("id")
        or "未命名项目"
    )


def main():
    render_header(
        title="测试用例管理",
        description="选择需求文档，进入对应的测试用例详情。",
        breadcrumb=["工作空间", "AI 测试中心", "测试用例管理"],
    )

    st.markdown("""
    <div class="gt-section">
        <div class="gt-section-title">需求列表</div>
        <div class="gt-section-desc">集中查看当前项目的需求文档，点击需求名称进入对应需求的用例详情。</div>
    </div>
    """, unsafe_allow_html=True)

    projects = list_projects()
    if not projects:
        st.warning("当前没有项目，请先创建项目")
        return

    # 需求列表 HTML 表格链接通过查询参数定位需求，再跳转到用例详情页。
    open_project_id = st.query_params.get("open_testcase_detail_project")
    open_document_id = st.query_params.get("open_testcase_detail_document")
    if open_project_id and open_document_id:
        valid_project_ids = {str(item.get("id") or "") for item in projects}
        if str(open_project_id) in valid_project_ids:
            st.session_state["testcase_detail_project_id"] = str(open_project_id)
            st.session_state["testcase_detail_document_id"] = str(open_document_id)
            del st.query_params["open_testcase_detail_project"]
            del st.query_params["open_testcase_detail_document"]
            st.switch_page("pages/16_测试用例详情.py")

    project_options = {get_project_name(item): item for item in projects}
    selected_project_name = st.selectbox(
        "项目",
        list(project_options.keys()),
        key="testcase_management_project",
    )
    project = project_options[selected_project_name]
    project_id = project["id"]

    try:
        project_documents = list_documents(
            project_id=project_id,
            include_deleted=True,
        )
    except Exception as exc:
        st.error(f"读取项目需求列表失败：{exc}")
        return

    analyses = list_requirement_analyses(project_id)
    active_analysis_by_document = {
        str(item.get("document_id") or ""): item
        for item in analyses
        if item.get("document_id") and item.get("is_active")
    }

    requirement_groups = {}
    for item in project_documents:
        requirement_groups.setdefault(
            item.get("document_key") or item.get("id"),
            [],
        ).append(item)

    requirement_items = []
    for versions in requirement_groups.values():
        active_versions = [
            item for item in versions
            if item.get("is_active") and not item.get("is_deleted")
        ]
        available_versions = [
            item for item in versions if not item.get("is_deleted")
        ]
        display_version = (
            active_versions[0]
            if active_versions
            else available_versions[0] if available_versions else versions[0]
        )
        requirement_items.append({
            "document": display_version,
            "active": bool(active_versions),
        })

    search_col, filter_col = st.columns(
        [12, 1],
        vertical_alignment="center",
        gap="small",
    )
    with search_col:
        requirement_search = st.text_input(
            "搜索需求文档",
            placeholder="搜索需求名称…",
            key=f"testcase_requirement_search_{project_id}",
            label_visibility="collapsed",
            width="stretch",
        )
    with filter_col:
        with st.popover(
            "筛选",
            icon=":material/filter_list:",
            help="筛选需求文档",
            width="stretch",
        ):
            st.markdown("**文档状态**")
            requirement_filter = st.radio(
                "需求文档状态筛选",
                options=["全部状态", "有效版本", "暂无有效版本"],
                key=f"testcase_requirement_filter_{project_id}",
                label_visibility="collapsed",
            )

    search_text = requirement_search.strip().casefold()
    filtered_requirements = []
    for entry in requirement_items:
        document = entry["document"]
        matches_search = (
            not search_text
            or search_text in str(document.get("document_name") or "").casefold()
            or search_text in str(document.get("document_key") or "").casefold()
        )
        matches_filter = (
            requirement_filter == "全部状态"
            or (requirement_filter == "有效版本" and entry["active"])
            or (requirement_filter == "暂无有效版本" and not entry["active"])
        )
        if matches_search and matches_filter:
            filtered_requirements.append(entry)

    if not filtered_requirements:
        st.info("暂无符合条件的需求文档。")
        return

    table_rows = []
    for entry in filtered_requirements:
        document = entry["document"]
        document_id = str(document.get("id") or "")
        document_name = str(document.get("document_name") or "未命名需求")
        active_analysis = active_analysis_by_document.get(document_id)
        current_batches = (
            list_generation_batches(
                project_id,
                requirement_analysis_id=active_analysis["id"],
            )
            if active_analysis and active_analysis.get("id")
            else []
        )
        current_batch = current_batches[0] if current_batches else None
        batch_label = (
            f"{current_batch.get('module') or '未命名批次'} | "
            f"{get_status_label(current_batch.get('status'))} | "
            f"{str(current_batch.get('id') or '')[:8]}"
            if current_batch
            else "暂无当前批次"
        )
        detail_url = (
            "?open_testcase_detail_project="
            + quote(str(project_id))
            + "&open_testcase_detail_document="
            + __import__("urllib.parse", fromlist=["quote"]).quote(document_id)
        )
        table_rows.append(
            "<tr>"
            f'<td class="gt-tapd-name"><a href="{html.escape(detail_url, quote=True)}" '
            f'title="查看该需求对应的测试用例详情">{html.escape(document_name)}</a></td>'
            f'<td class="gt-tapd-type">{html.escape(batch_label)}</td>'
            "</tr>"
        )

    # 与「测试点中心」使用完全相同的 HTML 表格结构和样式。
    st.html("""
    <style>
    .gt-tapd-wrap {
        width: 100%;
        overflow-x: auto;
        border: 1px solid #E5E7EB;
        border-radius: 8px;
        background: #FFFFFF;
    }
    .gt-tapd-table {
        width: 100%;
        border-collapse: separate;
        border-spacing: 0;
        table-layout: fixed;
        color: #303133;
        font-size: 13px;
    }
    .gt-tapd-table thead th {
        height: 42px;
        padding: 0 14px;
        text-align: left;
        white-space: nowrap;
        color: #606266;
        background: #F5F7FA;
        border-bottom: 1px solid #E4E7ED;
        font-weight: 600;
    }
    .gt-tapd-table tbody td {
        height: 48px;
        padding: 7px 14px;
        border-bottom: 1px solid #EBEEF5;
        vertical-align: middle;
        background: #FFFFFF;
    }
    .gt-tapd-table tbody tr:last-child td { border-bottom: 0; }
    .gt-tapd-table tbody tr:hover td { background: #F8FAFD; }
    .gt-tapd-table thead th:nth-child(1),
    .gt-tapd-table tbody td:nth-child(1) { width: 65%; }
    .gt-tapd-table thead th:nth-child(2),
    .gt-tapd-table tbody td:nth-child(2) { width: 35%; color: #606266; }
    .gt-tapd-table .gt-tapd-name a {
        color: #303133;
        text-decoration: none;
        font-weight: 500;
    }
    .gt-tapd-table .gt-tapd-name a:hover {
        color: #6D5CE7;
        text-decoration: underline;
    }
    @media (max-width: 640px) {
        .gt-tapd-table { min-width: 560px; }
    }
    </style>
    """)
    table_html = (
        '<div class="gt-tapd-wrap"><table class="gt-tapd-table">'
        '<thead><tr><th>需求名称</th><th>当前批次</th></tr></thead>'
        '<tbody>' + "".join(table_rows) + '</tbody></table></div>'
    )
    st.html(table_html)





if __name__ == "__main__":
    main()
