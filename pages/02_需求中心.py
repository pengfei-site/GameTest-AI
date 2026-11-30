
import hashlib
import html
import streamlit as st

from core.document_parser import parse_document
from database.repositories.project_repository import list_projects
from database.repositories.document_repository import create_document_version, list_documents
from core.document_storage import save_original_document
from components.header import render_header


# ============================================================
# 页面初始化
# ============================================================

def sync_document_name_from_file():
    """选择文件后，自动使用不含扩展名的文件名填充文档名称。"""
    selected = st.session_state.get("requirement_document_dialog")
    if selected is not None:
        import os
        st.session_state["document_name"] = os.path.splitext(selected.name)[0]


@st.dialog("上传游戏策划需求文档", width="large")
def show_requirement_upload_dialog():
    st.caption("填写文档信息并选择文件，支持 DOCX、PDF、Markdown 和 TXT 格式。")

    selected_file = st.file_uploader(
        "选择需求文档",
        type=["docx", "pdf", "md", "txt"],
        key="requirement_document_dialog",
        on_change=sync_document_name_from_file,
    )
    document_name_input = st.text_input(
        "文档名称",
        placeholder="选择文件后自动识别，也可手动修改",
        key="document_name",
    )
    document_key_input = st.text_input(
        "文档标识（document_key）",
        placeholder="例如：LOGIN_REQUIREMENT",
        key="document_key",
    )

    if st.button(
        "确认上传",
        type="primary",
        width="stretch",
        disabled=selected_file is None,
    ):
        if not document_name_input.strip():
            st.error("请输入文档名称。")
        elif not document_key_input.strip():
            st.error("请输入文档标识。")
        else:
            import uuid

            file_bytes = selected_file.getvalue()
            file_hash = hashlib.sha256(file_bytes).hexdigest()
            project_id = st.session_state.get("document_project_id")

            try:
                with st.spinner("正在解析并保存需求文档，请稍候..."):
                    result = parse_document(selected_file.name, file_bytes)
                    document_id = str(uuid.uuid4())
                    original_file_path = save_original_document(
                        project_id=str(project_id),
                        document_id=document_id,
                        file_name=selected_file.name,
                        file_bytes=file_bytes,
                    )
                    saved_document = create_document_version(
                        project_id=project_id,
                        document_key=document_key_input.strip(),
                        document_name=document_name_input.strip(),
                        file_type=result["file_type"],
                        file_path=original_file_path,
                        parsed_content=result["content"],
                        file_hash=file_hash,
                        page_count=result["page_count"],
                        char_count=result["char_count"],
                        document_id=document_id,
                    )

                st.session_state["document_upload_notice"] = {
                    "success": True,
                    "message": (
                        f"需求文档「{document_name_input.strip()}」解析并保存成功，"
                        f"已创建版本 V{saved_document['version']}。"
                    ),
                }
                st.rerun()

            except Exception as e:
                st.error(f"上传失败：文档解析或保存过程中发生错误。{e}")


def render_upload_action():
    """在页面标题右侧显示宽度缩小三分之一、右对齐的需求上传入口。"""
    _, _, button_col = st.columns([1, 1, 1])
    with button_col:
        if st.button("＋ 需求上传", type="primary", width="stretch"):
            show_requirement_upload_dialog()


render_header(
    title="需求中心",
    description="导入和管理游戏策划需求文档，为后续结构化分析提供原始需求依据。",
    breadcrumb=["工作空间", "需求中心"],
    actions=render_upload_action,
)


# ============================================================
# 页面专属样式
# ============================================================

# 页面样式由 styles/pages/requirements.css 统一管理。


# ============================================================
# 一、选择项目
# ============================================================



try:
    projects = list_projects()
except Exception as e:
    st.error(f"项目列表加载失败：{e}")
    st.stop()

if not projects:
    st.warning("当前没有可用的游戏项目，请先创建项目。")
    st.stop()

project_map = {
    project["id"]: project
    for project in projects
}

project_ids = list(project_map.keys())
if st.session_state.get("document_project_id") not in project_map:
    st.session_state["document_project_id"] = project_ids[0]

selected_project_id = st.session_state["document_project_id"]
selected_project = project_map[selected_project_id]

try:
    project_documents = list_documents(
        project_id=selected_project_id,
        include_deleted=True,
    )
except Exception as e:
    st.error(f"项目需求文档概览加载失败：{e}")
    st.stop()

document_groups = {}
for item in project_documents:
    document_groups.setdefault(item["document_key"], []).append(item)

total_document_count = len(document_groups)
total_history_versions = len(project_documents)

project_name = html.escape(str(selected_project.get("name") or "未命名项目"))
project_description = html.escape(str(selected_project.get("description") or "暂无项目描述"))
project_status = selected_project.get("status", "active")
status_label = "已归档" if project_status == "archived" else "进行中"

project_col, stats_col = st.columns([1.15, 1.85], gap="medium", vertical_alignment="center")
with project_col:
    with st.container(key="document_project_picker_shell"):
        st.html(f"""
        <div class="gt-version-project-picker">
            <div class="gt-version-project-heading">
                <div class="gt-version-project-title">🎮 {project_name}</div>
                <span class="gt-project-status {'archived' if project_status == 'archived' else 'active'}">● {status_label}</span>
            </div>
            <div class="gt-version-project-desc">{project_description}</div>
            <div class="gt-version-project-id">项目 ID：{html.escape(str(selected_project_id))}</div>
        </div>
        """)
        with st.popover("切换项目", width="stretch"):
            for project_id in project_ids:
                project = project_map[project_id]
                is_current = project_id == selected_project_id
                option_name = html.escape(str(project.get("name") or "未命名项目"))
                option_desc = html.escape(str(project.get("description") or "暂无项目描述"))
                option_id = html.escape(str(project_id))
                option_status = "已归档" if project.get("status") == "archived" else "进行中"
                with st.container():
                    st.html(f"""
                    <div class="gt-project-option {'is-current' if is_current else ''}">
                        <div class="gt-project-option-heading">
                            <strong>🎮 {option_name}</strong>
                            <span class="gt-project-status {'archived' if project.get('status') == 'archived' else 'active'}">{option_status}</span>
                        </div>
                        <div class="gt-project-option-desc">{option_desc}</div>
                        <div class="gt-project-option-id">项目 ID：{option_id}</div>
                    </div>
                    """)
                    if not is_current and st.button("选择此项目", key=f"choose_document_project_{project_id}", width="stretch"):
                        st.session_state["document_project_id"] = project_id
                        st.rerun()

with stats_col:
    with st.container(key="document_project_stats"):
        metric_cols = st.columns(2, gap="small")
        for col, value, label in zip(
            metric_cols,
            [total_document_count, total_history_versions],
            ["需求文档", "历史版本"],
        ):
            with col:
                st.metric(label, value)




# ============================================================
# 二、需求列表（TAPD 风格）
# ============================================================

st.markdown("""
<div class="gt-section">
    <div class="gt-section-title">需求列表</div>
    <div class="gt-section-desc">集中查看当前项目的需求文档，支持关键词检索。</div>
</div>
""", unsafe_allow_html=True)

requirement_groups = {}
for item in project_documents:
    requirement_groups.setdefault(item["document_key"], []).append(item)

requirement_items = []
for key, versions in requirement_groups.items():
    active_versions = [item for item in versions if item.get("is_active") and not item["is_deleted"]]
    available_versions = [item for item in versions if not item["is_deleted"]]
    # 需求列表始终展示未删除版本中版本号最高的版本，不受手动设定的有效版本影响。
    display_version = max(available_versions or versions, key=lambda item: int(item.get("version") or 0))
    requirement_items.append({
        "document": display_version,
        "version_count": len(versions),
        "active": bool(active_versions),
        "has_available": bool(available_versions),
    })

requirement_search = st.text_input(
    "搜索需求文档",
    placeholder="搜索文档名称…",
    key="requirement_list_search",
    label_visibility="collapsed",
    width="stretch",
)
search_text = requirement_search.strip().lower()
filtered_requirements = []
for entry in requirement_items:
    doc = entry["document"]
    matches_search = (
        not search_text
        or search_text in str(doc.get("document_name") or "").lower()
    )
    if matches_search:
        filtered_requirements.append(entry)

if not filtered_requirements:
    st.info("暂无符合条件的需求文档。点击右上角「需求上传」添加文档。")
else:
    table_rows = []
    for entry in filtered_requirements:
        doc = entry["document"]
        name = str(doc.get("document_name") or "未命名文档")
        version = f"Ver. {doc.get('version') or 1}"
        created_at = str(doc.get("created_at") or "未知")
        version_count = str(entry.get("version_count") or 0)
        document_key_value = str(doc.get("document_key") or "")
        detail_url = (
            "/requirement-detail"
            f"?project_id={__import__('urllib.parse', fromlist=['quote']).quote(str(selected_project_id))}"
            f"&document_key={__import__('urllib.parse', fromlist=['quote']).quote(document_key_value)}"
        )
        table_rows.append(
            "<tr>"
            f'<td class="gt-tapd-name"><a href="{html.escape(detail_url, quote=True)}">{html.escape(name)}</a></td>'
            f'<td class="gt-tapd-version">{html.escape(version)}</td>'
            f'<td class="gt-tapd-created">{html.escape(created_at)}</td>'
            f'<td class="gt-tapd-count">{html.escape(version_count)}</td>'
            "</tr>"
        )

    table_html = (
        '<div class="gt-tapd-wrap"><table class="gt-tapd-table">'
        '<thead><tr><th>需求名称</th><th>当前版本</th><th>创建时间</th><th>历史版本数量</th></tr></thead>'
        '<tbody>' + "".join(table_rows) + '</tbody></table></div>'
    )
    st.html(table_html)

st.caption("提示：文档版本查看、恢复和删除操作请前往「需求详情」页面。")


# ============================================================
# 三、上传结果提示
# ============================================================

upload_notice = st.session_state.pop("document_upload_notice", None)
if upload_notice:
    if upload_notice.get("success"):
        st.toast(upload_notice.get("message", "需求文档上传成功。"), icon="✅")
    else:
        st.error(upload_notice.get("message", "需求文档上传失败。"))


st.divider()
st.caption("GameTest AI · 需求文档管理")
