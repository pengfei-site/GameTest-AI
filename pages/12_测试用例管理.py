import html

import streamlit as st
from components.header import render_header

from database.repositories.project_repository import list_projects
from database.repositories.document_repository import list_documents
from database.repositories.requirement_repository import list_requirement_analyses
from database.repositories.test_case_generation_batch_repository import list_generation_batches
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
    status_color, status_bg = (
        ("#64748B", "#F1F5F9")
        if project_status == "archived"
        else ("#15803D", "#DCFCE7")
    )

    # 统计当前项目全部生成批次中的有效候选用例。
    project_batches = list_generation_batches(project_id)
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

    st.html("""
    <style>
    /* 需求列表标题与说明文字沿用需求中心样式。 */
    .gt-section {
        margin: 1.5rem 0 0.8rem 0;
    }
    .gt-section-title {
        font-size: 1.05rem;
        font-weight: 650;
        color: #292746;
        margin-bottom: 0.25rem;
    }
    .gt-section-desc {
        font-size: 0.85rem;
        color: #85839a;
        margin-bottom: 0.8rem;
    }

    div[data-testid="stVerticalBlock"].st-key-testcase_management_project_picker_shell {
        position:relative!important;height:132px!important;min-height:132px!important;
        max-height:132px!important;box-sizing:border-box;overflow:visible!important;
        background:#fff!important;border:1px solid #E7EAF1!important;border-radius:12px!important;
        padding:12px 18px!important;box-shadow:0 2px 8px rgba(23,32,51,.04);
        transition:border-color .15s,box-shadow .15s;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_management_project_picker_shell:hover {
        border-color:#C9C4E8!important;box-shadow:0 3px 10px rgba(23,32,51,.06);
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_management_project_picker_shell::after {
        content:"⌄";position:absolute;right:16px;bottom:12px;z-index:3;
        color:#8490A3;font-size:20px;line-height:1;font-weight:600;pointer-events:none;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_management_project_picker_shell [data-testid="stPopover"] {
        position:static!important;z-index:2!important;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_management_project_picker_shell [data-testid="stPopover"] button[aria-haspopup="dialog"] {
        position:absolute!important;inset:0!important;z-index:5!important;display:block!important;
        width:100%!important;height:132px!important;min-height:132px!important;max-height:132px!important;
        max-width:none!important;margin:0!important;padding:0!important;opacity:0!important;
        color:transparent!important;background:transparent!important;border:0!important;
        box-shadow:none!important;cursor:pointer!important;
    }
    </style>
    """)

    project_col, stats_col = st.columns(
        [1.15, 1.85], gap="medium", vertical_alignment="center"
    )
    with project_col:
        with st.container(key="testcase_management_project_picker_shell"):
            st.html(
                f'<div style="color:#172033;padding:2px 2px 18px;min-height:92px;box-sizing:border-box">'
                f'<div style="display:flex;align-items:center;justify-content:space-between;gap:12px">'
                f'<strong>🎮 {project_name}</strong>'
                f'<span style="border-radius:20px;padding:3px 8px;color:{status_color};background:{status_bg};font-size:11px">● {status_label}</span>'
                f'</div><div style="color:#64748B;font-size:12px;margin-top:8px">{project_description}</div>'
                f'<div style="color:#94A3B8;font-size:10px;margin-top:7px">项目 ID：{html.escape(project_id)}</div></div>'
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
                    color, bg = (
                        ("#64748B", "#F1F5F9")
                        if option_project.get("status") == "archived"
                        else ("#15803D", "#DCFCE7")
                    )
                    with st.container():
                        st.html(
                            f'<div style="border:1px solid {"#8B7CF6" if current else "#E5E7EB"};'
                            f'background:{"#F8F7FF" if current else "#FFF"};border-radius:11px;'
                            f'padding:13px 15px;margin:5px 0"><strong>🎮 {name}</strong>'
                            f'<span style="float:right;color:{color};background:{bg};padding:3px 8px;'
                            f'border-radius:20px;font-size:11px">'
                            f'{"已归档" if option_project.get("status") == "archived" else "进行中"}'
                            f'</span><div style="color:#64748B;font-size:12px;margin-top:7px">{desc}</div>'
                            f'<div style="color:#94A3B8;font-size:10px;margin-top:7px">'
                            f'项目 ID：{html.escape(option_project_id)}</div></div>'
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

    # 使用 Streamlit 原生页面链接直接进入详情页，定位参数由目标页面 URL 接收。
    st.html("""
    <style>
    /* 与测试点中心需求列表保持一致的表头、行高、边框、留白和悬停效果。 */
    .gt-requirement-list-header {
        display: grid;
        grid-template-columns: 65% 35%;
        align-items: center;
        height: 42px;
        padding: 0 14px;
        color: #606266;
        background: #F5F7FA;
        border: 1px solid #E4E7ED;
        border-bottom: 1px solid #E4E7ED;
        border-radius: 8px 8px 0 0;
        font-size: 13px;
        font-weight: 600;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_requirement_rows {
        border: 1px solid #E5E7EB;
        border-top: 0;
        border-radius: 0 0 8px 8px;
        overflow: hidden;
        background: #FFFFFF;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_requirement_rows [data-testid="stHorizontalBlock"] {
        min-height: 48px;
        align-items: center;
        padding: 7px 14px;
        border-bottom: 1px solid #EBEEF5;
        background: #FFFFFF;
        box-sizing: border-box;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_requirement_rows [data-testid="stHorizontalBlock"]:hover {
        background: #F8FAFD;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_requirement_rows [data-testid="stHorizontalBlock"]:last-child {
        border-bottom: 0;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_requirement_rows a[data-testid="stPageLink-NavLink"] {
        color: #303133;
        text-decoration: none;
        font-size: 13px;
        font-weight: 500;
        padding: 0;
        min-height: 0;
        background: transparent;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_requirement_rows a[data-testid="stPageLink-NavLink"]:hover {
        color: #6D5CE7;
        text-decoration: underline;
    }
    div[data-testid="stVerticalBlock"].st-key-testcase_requirement_rows [data-testid="stMarkdownContainer"] {
        font-size: 13px;
        color: #606266;
    }
    </style>
    """)
    st.html(
        '<div class="gt-requirement-list-header">'
        '<span>需求名称</span><span>当前批次</span></div>'
    )
    with st.container(key="testcase_requirement_rows"):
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
            name_col, batch_col = st.columns([65, 35], gap="small")
            with name_col:
                if current_batch:
                    st.page_link(
                        "pages/16_测试用例详情.py",
                        label=document_name,
                        query_params={
                            "testcase_project_id": str(project_id),
                            "testcase_document_id": document_id,
                        },
                    )
                else:
                    st.markdown(
                        f'<span style="color:#303133;font-size:13px">'
                        f'{html.escape(document_name)}</span>',
                        unsafe_allow_html=True,
                    )
            with batch_col:
                st.markdown(
                    f'<span style="color:#606266;font-size:13px">'
                    f'{html.escape(batch_label)}</span>',
                    unsafe_allow_html=True,
                )





if __name__ == "__main__":
    main()
