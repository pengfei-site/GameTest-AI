import html
from urllib.parse import urlencode

import streamlit as st
from components.header import render_header

from database.repositories.project_repository import list_projects
from database.repositories.document_repository import list_documents
from database.repositories.requirement_repository import list_requirement_analyses
from database.repositories.test_case_generation_batch_repository import (
    list_generation_batches as list_test_case_generation_batches,
)
from database.repositories.generation_batch_repository import (
    list_generation_batches as list_test_point_generation_batches,
)
from database.repositories.test_case_candidate_repository import list_candidates_by_batch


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
        "ready_for_manual_review": "待人工审核",
        "needs_manual_review": "需要人工审核",
        "review_failed": "审核失败",
        "validation_failed": "校验失败",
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
        title="测试用例中心",
        description="选择需求文档，进入对应的测试用例详情。",
        breadcrumb=["工作空间", "测试用例中心"],
    )

    projects = list_projects()
    if not projects:
        st.warning("当前没有项目，请先创建项目")
        return

    project_options = {
        str(item.get("id")): item
        for item in projects
        if item.get("id")
    }
    project_ids = list(project_options)
    if st.session_state.get("testcase_management_project") not in project_options:
        st.session_state["testcase_management_project"] = project_ids[0]
    project_id = str(st.session_state["testcase_management_project"])
    project = project_options[project_id]

    project_name = html.escape(str(
        project.get("project_name") or project.get("name") or "未命名项目"
    ))
    project_description = html.escape(str(
        project.get("description") or "暂无项目描述"
    ))
    project_status = project.get("status", "active")
    status_label = "已归档" if project_status == "archived" else "进行中"
    status_class = "archived" if project_status == "archived" else "active"

    # 统计当前项目全部生成批次中的有效候选用例。
    project_batches = list_test_case_generation_batches(project_id)
    project_candidates = []
    for batch_item in project_batches:
        project_candidates.extend(
            candidate
            for candidate in list_candidates_by_batch(batch_item["id"])
            if not candidate.get("is_deleted", False)
        )
    testcase_total = len(project_candidates)
    testcase_pending = sum(
        1 for candidate in project_candidates
        if candidate.get("manual_review_status") == "pending"
    )

    # 页面样式由 styles/pages/test-cases.css 统一管理。



    project_col, stats_col = st.columns(
        [1.15, 1.85], gap="medium", vertical_alignment="center"
    )
    with project_col:
        with st.container(key="testcase_management_project_picker_shell"):
            st.html(
                f'<div class="tc-project-summary">'
                f'<div class="tc-project-summary-heading">'
                f'<strong>🎮 {project_name}</strong>'
                f'<span class="gt-project-status {status_class}">● {status_label}</span>'
                f'</div><div class="tc-project-description">{project_description}</div>'
                f'<div class="tc-project-id">项目 ID：{html.escape(project_id)}</div></div>'
            )
            )
            with st.popover("切换项目", width="stretch"):
                for option_project_id in project_ids:
                    option_project = project_options[option_project_id]
                    name = html.escape(str(
                        option_project.get("project_name")
                        or option_project.get("name")
                        or "未命名项目"
                    ))
                    desc = html.escape(str(
                        option_project.get("description") or "暂无项目描述"
                    ))
                    current = option_project_id == project_id
                    option_status_class = (
                        "archived"
                        if option_project.get("status") == "archived"
                        else "active"
                    )
                    option_card_class = "is-current" if current else ""
                    with st.container():
                        st.html(
                            f'<div class="tc-project-option {option_card_class}">'
                            f'<div class="tc-project-option-heading"><strong>🎮 {name}</strong>'
                            f'<span class="gt-project-status {option_status_class}">'
                            f'{"已归档" if option_project.get("status") == "archived" else "进行中"}'
                            f'</span></div><div class="tc-project-description">{desc}</div>'
                            f'<div class="tc-project-id">项目 ID：{html.escape(option_project_id)}</div></div>'
                        )
                        if not current and st.button(
                            "选择此项目",
                            key=f"choose_testcase_project_{option_project_id}",
                            width="stretch",
                        ):
                            st.session_state["testcase_management_project"] = option_project_id
                            st.rerun()
    with stats_col:
        total_col, review_col = st.columns(2, gap="medium")
        with total_col:
            st.metric("测试用例数量", testcase_total)
        with review_col:
            st.metric("待审核", testcase_pending)

    st.markdown("""
    <div class="gt-section">
        <div class="gt-section-title">需求列表</div>
        <div class="gt-section-desc">集中查看当前项目的需求文档，点击需求名称进入对应需求的用例详情。</div>
    </div>
    """, unsafe_allow_html=True)

    try:
        project_documents = list_documents(
            project_id=project_id,
            include_deleted=True,
        )
    except Exception as exc:
        st.error(f"读取项目需求列表失败：{exc}")
        return

    analyses = list_requirement_analyses(project_id)
    analysis_by_id = {
        str(item.get("id") or ""): item
        for item in analyses
        if item.get("id")
    }
    # 需求列表的“当前批次”以测试点批次的动态有效状态为准，
    # 不要求该批次必须关联最新一条需求分析记录。
    effective_test_point_batch_by_document = {}
    for batch in list_test_point_generation_batches(project_id):
        if batch.get("batch_status") != "effective":
            continue
        analysis = analysis_by_id.get(
            str(batch.get("requirement_analysis_id") or "")
        )
        document_id = str((analysis or {}).get("document_id") or "")
        if document_id and document_id not in effective_test_point_batch_by_document:
            effective_test_point_batch_by_document[document_id] = {
                **batch,
                "module": (analysis or {}).get("module"),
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

    requirement_search = st.text_input(
        "搜索需求文档",
        placeholder="搜索需求名称…",
        key=f"testcase_requirement_search_{project_id}",
        label_visibility="collapsed",
        width="stretch",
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
        if matches_search:
            filtered_requirements.append(entry)

    if not filtered_requirements:
        st.info("暂无符合条件的需求文档。")
        return

    # 需求列表使用与测试点中心相同的 HTML 表格结构和样式。
    table_rows = []
    for entry in filtered_requirements:
        document = entry["document"]
        document_id = str(document.get("id") or "")
        document_name = str(document.get("document_name") or "未命名需求")
        current_point_batch = effective_test_point_batch_by_document.get(document_id)
        current_analysis_id = str(
            (current_point_batch or {}).get("requirement_analysis_id") or ""
        )
        testcase_batches = (
            list_test_case_generation_batches(
                project_id,
                requirement_analysis_id=current_analysis_id,
            )
            if current_analysis_id
            else []
        )
        current_batch = testcase_batches[0] if testcase_batches else None
        batch_label = (
            str(current_batch.get("id") or "暂无")
            if current_batch
            else "暂无用例批次"
        )

        if current_batch:
            detail_query = urlencode({
                "testcase_project_id": str(project_id),
                "testcase_document_id": document_id,
            })
            detail_url = f"/test-case-detail?{detail_query}"
            document_name_cell = (
                f'<a href="{html.escape(detail_url, quote=True)}" '
                f'title="查看该需求对应的测试用例详情">'
                f'{html.escape(document_name)}</a>'
            )
        else:
            document_name_cell = html.escape(document_name)

        table_rows.append(
            "<tr>"
            f'<td class="gt-tapd-name">{document_name_cell}</td>'
            f'<td class="gt-tapd-type">{html.escape(batch_label)}</td>'
            "</tr>"
        )

    # 需求列表表格样式由 styles/pages/test-cases.css 管理。

    table_html = (
        '<div class="gt-tapd-wrap"><table class="gt-tapd-table">'
        '<thead><tr><th>需求名称</th><th>当前批次</th></tr></thead>'
        '<tbody>' + "".join(table_rows) + '</tbody></table></div>'
    )
    st.html(table_html)





if __name__ == "__main__":
    main()
