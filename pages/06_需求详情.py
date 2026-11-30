import base64
import hashlib
import html
import json
from io import BytesIO
from pathlib import Path
import streamlit as st

from core.document_storage import read_original_document

from components.header import render_header
from database.repositories.project_repository import list_projects
from database.repositories.document_repository import (
    list_documents,
)
from database.repositories.requirement_repository import (
    list_requirement_analyses,
    create_requirement_analysis,
)
from database.repositories.requirement_analysis_job_repository import (
    acquire_requirement_analysis_job,
    finish_requirement_analysis_job,
)
from database.repositories.requirement_analysis_question_repository import (
    list_question_resolutions,
    save_question_resolution,
)
from core.requirement_analyzer import analyze_requirement
from core.time_utils import format_local_datetime


# 优先读取列表页通过 session_state 传递的定位信息；同时兼容直接使用 URL 参数打开。
# URL 参数优先，确保从测试点详情返回时能准确恢复当前需求文档。
project_id = st.query_params.get("project_id", "") or st.session_state.get("requirement_detail_project_id", "")
document_key = st.query_params.get("document_key", "") or st.session_state.get("requirement_detail_document_key", "")


render_header(
    title="需求详情",
    description="AI 从当前文档版本中提取业务规则、前置条件、业务状态、数值约束、异常场景以及待策划确认的问题。",
    breadcrumb=["工作空间", "需求中心", "需求详情"],
)

if not project_id or not document_key:
    st.warning("缺少需求文档定位信息，请从需求文档列表重新进入。")
    if st.button("返回需求列表", type="primary", width="stretch"):
        st.switch_page("pages/02_需求中心.py")
    st.stop()

try:
    projects = list_projects()
    project_map = {str(item["id"]): item for item in projects}
    project = project_map.get(str(project_id))
    if project is None:
        st.error("所属项目不存在或已不可用。")
        st.stop()
    versions = list_documents(project_id=str(project_id), document_key=str(document_key), include_deleted=True)
except Exception as exc:
    st.error(f"需求详情加载失败：{exc}")
    st.stop()

if not versions:
    st.warning("未找到对应的需求文档版本。")
    st.stop()

available_versions = [item for item in versions if not item.get("is_deleted")]
default_version = available_versions[0] if available_versions else versions[0]
version_map = {
    (
        f"Ver.{item.get('version', 1)} · 当前有效版本"
        if item.get("is_active") and not item.get("is_deleted")
        else f"Ver.{item.get('version', 1)} · 已删除"
        if item.get("is_deleted")
        else f"Ver.{item.get('version', 1)} · 历史版本"
    ): item
    for item in versions
}
default_version_label = next(
    label for label, item in version_map.items()
    if str(item.get("id")) == str(default_version.get("id"))
)
project_name = str(project.get("name") or "未命名项目")



st.html(f"""
<style>
.gt-detail-hero {{ background:#FFFFFF; border:1px solid #E7EAF1; border-radius:12px; padding:20px 22px; margin:8px 0 20px; box-shadow:0 2px 8px rgba(31,41,55,.04); }}
.gt-detail-title {{ color:#302D50; font-size:20px; line-height:1.45; font-weight:750; }}
.gt-detail-current-version {{ flex-shrink:0; color:#5D50A8; background:#F1EFFF; border:1px solid #E6E1FF; border-radius:999px; padding:6px 12px; font-size:12px; font-weight:700; white-space:nowrap; }}
.gt-detail-sub {{ color:#8490A3; font-size:14px; line-height:1.7; margin:0; }}
.gt-detail-version {{ border:1px solid #E7EAF1; border-radius:10px; padding:12px 14px; margin:7px 0; background:#fff; }}
/* 需求分析统计卡片：与用例详情页保持一致。 */
.gt-analysis-stat {{
    background: linear-gradient(145deg, #ffffff, #f8f7ff);
    border: 1px solid #e9e6f5;
    border-radius: 13px;
    padding: 15px 17px;
    min-height: 100px;
    box-sizing: border-box;
}}
.gt-analysis-stat-label {{
    color: #77758b;
    font-size: 0.82rem;
    margin-bottom: 8px;
}}
.gt-analysis-stat-value {{
    color: #302b50;
    font-size: 1.8rem;
    font-weight: 750;
    line-height: 1.2;
}}
/* 当前需求版本的 AI 结构化分析启动按钮固定使用红色，不随 primary 主题状态变蓝 */
div[class*="st-key-detail_run_analysis_"] button,
div[class*="st-key-detail_run_analysis_"] [data-testid="stBaseButton-primary"] {{
  color:#FFFFFF !important;
  background:#D92D20 !important;
  background-color:#D92D20 !important;
  border:1px solid #D92D20 !important;
  box-shadow:none !important;
}}
div[class*="st-key-detail_run_analysis_"] button:hover:not(:disabled),
div[class*="st-key-detail_run_analysis_"] [data-testid="stBaseButton-primary"]:hover:not(:disabled) {{
  color:#FFFFFF !important;
  background:#B42318 !important;
  background-color:#B42318 !important;
  border-color:#B42318 !important;
}}
div[class*="st-key-detail_run_analysis_"] button:disabled,
div[class*="st-key-detail_run_analysis_"] [data-testid="stBaseButton-primary"]:disabled {{
  color:#FFFFFF !important;
  background:#EFA39D !important;
  background-color:#EFA39D !important;
  border-color:#EFA39D !important;
  opacity:1 !important;
}}

[class*="st-key-question_resolution_display_"] button {{ width:100%; display:flex !important; justify-content:flex-start !important; align-items:flex-start !important; text-align:left !important; white-space:pre-wrap; overflow-wrap:anywhere; color:#303133 !important; background:#FFFFFF !important; border:0 !important; box-shadow:none !important; border-radius:0 !important; padding:11px 14px !important; min-height:0 !important; height:auto !important; font-size:13px !important; font-weight:400 !important; line-height:1.65 !important; border-bottom:1px solid #EBEEF5 !important; }}
[class*="st-key-question_resolution_display_"] button > div {{ width:100% !important; flex:1 1 100% !important; text-align:left !important; justify-content:flex-start !important; }}
[class*="st-key-question_resolution_display_"] button p {{ width:100% !important; text-align:left !important; margin:0 !important; }}\n[class*="st-key-question_resolution_display_"] button:hover {{ color:#5D50A8 !important; background:#F8FAFD !important; }}\n.gt-analysis-module {{ display:flex; align-items:center; gap:10px; height:42px; box-sizing:border-box; font-size:15px !important; line-height:20px !important; font-weight:700; color:#37316F; background:transparent; border:0; border-radius:0; padding:0 10px; margin:0; }}
.gt-analysis-index {{ position:static; display:inline-flex; align-items:center; margin-left:0; transform:none; font-size:15px; line-height:20px; color:#85899A; font-weight:500; }}
.gt-analysis-title {{ position:relative; top:-6px; }}
.gt-analysis-index {{ position:relative; top:-6px; }}
.stHorizontalBlock:has(.gt-analysis-module) {{ min-height:48px; box-sizing:border-box; background:linear-gradient(110deg,#F7F5FF,#FCFBFF); border:1px solid #E7E2FF; border-radius:10px; padding:2px 0 2px 12px; margin:2px 0 14px; box-shadow:0 1px 3px rgba(55,49,111,.04); }}
.stHorizontalBlock:has(.gt-analysis-module) [data-testid="column"] {{ align-self:center !important; }}
.stHorizontalBlock:has(.gt-analysis-module) [data-testid="stCheckbox"] {{ margin:0 !important; transform:translateX(36px); }}
.stHorizontalBlock:has(.gt-analysis-module) [data-testid="column"]:last-child [data-testid="stCheckbox"] {{ width:100%; display:flex; justify-content:flex-end; transform:translateX(10px); }}
.stHorizontalBlock:has(.gt-analysis-module) [data-testid="column"]:last-child [data-testid="stCheckbox"] label {{ margin-left:auto !important; }}
.stHorizontalBlock:has(.gt-analysis-module) [data-testid="stCheckbox"] label {{ display:flex !important; align-items:center !important; gap:7px; margin:0 !important; }}
.stHorizontalBlock:has(.gt-analysis-module) [data-testid="stCheckbox"] label p {{ font-size:13px !important; line-height:18px !important; font-weight:650 !important; color:#4B5563; margin:0 !important; }}
.stHorizontalBlock:has(.gt-analysis-module) .gt-analysis-module {{ border:0 !important; background:transparent; padding:0 4px 0 10px; margin:0; }}
.gt-analysis-banner {{ background:linear-gradient(120deg,#F4F1FF 0%,#FAF9FF 100%); border:1px solid #E9E4FF; border-radius:14px; padding:20px 22px; margin:12px 0 16px; }}
.gt-analysis-banner-title {{ color:#433B83; font-size:16px; font-weight:750; margin-bottom:7px; }}
.gt-analysis-banner-desc {{ color:#77728F; font-size:13px; line-height:1.8; }}
.gt-analysis-summary {{ background:#F8FAFF; border:1px solid #E5EAF5; border-radius:10px; padding:16px 18px; line-height:1.9; color:#30384B; font-size:14px; }}
.gt-analysis-item {{ background:#fff; border:1px solid #E8ECF3; border-radius:10px; padding:14px 16px; margin:9px 0; box-shadow:0 1px 3px rgba(31,41,55,.025); }}
.gt-analysis-item-head {{ display:flex; align-items:center; gap:9px; flex-wrap:wrap; color:#30364A; font-size:13px; }}
.gt-rule-id {{ color:#5D50A8; background:#F1EFFF; border:1px solid #E6E1FF; border-radius:6px; padding:4px 8px; font-size:11px; font-weight:750; letter-spacing:.2px; }}
.st-key-pending-question-table-grid {{ border:1px solid #E5E7EB !important; border-radius:8px !important; background:#FFFFFF !important; overflow:hidden !important; gap:0 !important; margin:0 !important; padding:0 !important; }}
.st-key-pending-question-table-grid [data-testid="stVerticalBlock"] {{ gap:0 !important; row-gap:0 !important; }}
.st-key-pending-question-table-grid [data-testid="stHorizontalBlock"] {{ gap:0 !important; column-gap:0 !important; margin:0 !important; padding:0 !important; }}
.st-key-pending-question-table-grid [data-testid="column"] {{ padding:0 !important; margin:0 !important; }}
.st-key-pending-question-table-grid [data-testid="stElementContainer"], .st-key-pending-question-table-grid [data-testid="stMarkdown"] {{ margin-block:0 !important; padding-block:0 !important; }}
.gt-question-table-head {{ height:42px; box-sizing:border-box; padding:0 14px; display:flex; align-items:center; white-space:nowrap; color:#606266; background:#F5F7FA; border-bottom:1px solid #E4E7ED; font-size:13px; font-weight:600; }}
.gt-question-table-cell {{ box-sizing:border-box; padding:11px 14px; color:#303133; background:#FFFFFF; border-bottom:1px solid #EBEEF5; font-size:13px; line-height:1.65; white-space:pre-wrap; overflow-wrap:anywhere; }}
.gt-question-table-number {{ color:#5D50A8; font-weight:600; }}
.st-key-pending-question-table-grid [data-testid="stHorizontalBlock"]:has(.gt-question-table-cell):hover {{ background:#F8FAFD !important; }}
.st-key-pending-question-table-grid [data-testid="stHorizontalBlock"]:has(.gt-question-table-cell):last-child .gt-question-table-cell {{ border-bottom:0; }}
.st-key-pending-question-table-grid [data-testid="stButton"] {{ padding:7px 10px !important; }}
/* Streamlit 会把 key 加在容器自身，而非一定加在其父节点；同时压缩根容器和内部布局块。 */
.st-key-pending-question-table {{ gap:0 !important; margin:0 !important; padding:0 !important; }}
.st-key-pending-question-table[data-testid="stVerticalBlock"],
.st-key-pending-question-table [data-testid="stVerticalBlock"] {{ gap:0 !important; row-gap:0 !important; }}
.st-key-pending-question-table [data-testid="stHorizontalBlock"] {{ gap:0 !important; column-gap:0 !important; margin:0 !important; padding:0 !important; }}
.st-key-pending-question-table [data-testid="column"] {{ padding:0 !important; margin:0 !important; }}
.st-key-pending-question-table-grid [class*="st-key-pending-question-row-"] {{ gap:0 !important; margin:0 !important; padding:0 !important; border:0 !important; }}
.st-key-pending-question-table-grid [class*="st-key-pending-question-row-"] [data-testid="stVerticalBlock"] {{ gap:0 !important; row-gap:0 !important; }}
.st-key-pending-question-table-grid [class*="st-key-pending-question-row-"] [data-testid="stHorizontalBlock"] {{ gap:0 !important; column-gap:0 !important; margin:0 !important; padding:0 !important; align-items:stretch !important; }}
.st-key-pending-question-table-grid [class*="st-key-pending-question-row-"] [data-testid="column"] {{ padding:0 !important; margin:0 !important; }}
.st-key-pending-question-table-grid [class*="st-key-pending-question-row-"]:hover {{ background:#F8FAFD !important; }}
.st-key-pending-question-table-grid [class*="st-key-pending-question-row-"] [data-testid="stMarkdown"] {{ margin:0 !important; padding:0 !important; }}
.st-key-pending-question-table-grid .gt-question-table-cell {{ min-height:0 !important; }}
.st-key-pending-question-table [data-testid="stElementContainer"],
.st-key-pending-question-table [data-testid="stMarkdown"] {{ margin-block:0 !important; padding-block:0 !important; }}
.st-key-pending-question-table [class*="st-key-question_resolution_display_"] {{ margin:0 !important; padding:0 !important; }}
.st-key-pending-question-table [class*="st-key-question_resolution_display_"] [data-testid="stVerticalBlock"] {{ gap:0 !important; row-gap:0 !important; }}

.gt-analysis-tag {{ color:#24734B; background:#EAF7EF; border:1px solid #D8F0E1; border-radius:20px; padding:3px 9px; font-size:11px; font-weight:650; white-space:nowrap; }}
.gt-analysis-tag-warning {{ color:#9A5A0B; background:#FFF4E2; border-color:#F7E4C2; }}
.gt-analysis-item-body {{ color:#394256; line-height:1.85; margin-top:10px; white-space:pre-wrap; font-size:13px; overflow-wrap:anywhere; }}
.gt-analysis-source {{ color:#7B8496; font-size:12px; line-height:1.75; margin-top:10px; background:#F8F9FC; border-radius:7px; padding:8px 10px; overflow-wrap:anywhere; }}
.gt-analysis-question {{ display:flex; align-items:flex-start; gap:10px; background:#FFFAF1; border:1px solid #F3E4C8; border-radius:10px; padding:13px 15px; margin:9px 0; line-height:1.8; color:#65491F; font-size:13px; }}
.gt-analysis-group-title {{ display:flex; align-items:center; gap:8px; color:#343653; font-size:13px; font-weight:750; margin:20px 0 9px; padding-bottom:8px; border-bottom:1px solid #EEF0F5; }}
.gt-analysis-group-title:before {{ content:""; width:4px; height:15px; border-radius:4px; background:#8175D5; display:inline-block; }}
.gt-analysis-metrics {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:8px; margin:0 0 14px; }}
.gt-analysis-metric {{ background:#FAFAFE; border:1px solid #ECEBF5; border-radius:9px; padding:10px 12px; }}
.gt-analysis-metric strong {{ display:block; color:#39356B; font-size:19px; line-height:1.3; }}
.gt-analysis-metric span {{ color:#85899A; font-size:11px; }}
/* 需求详情顶部信息卡片：固定白色背景与卡片边界 */
.st-key-requirement-detail-card {{
  background: #FFFFFF !important;
  border: 1px solid #E7EAF1 !important;
  border-radius: 12px !important;
  padding: 20px 22px !important;
  box-shadow: 0 2px 8px rgba(31,41,55,.04) !important;
}}
.st-key-requirement-detail-card [data-testid="stVerticalBlock"] {{
  background: transparent !important;
  gap: 10px !important;
  row-gap: 10px !important;
}}
.st-key-requirement-detail-card [data-testid="stElementContainer"] {{
  margin-block: 0 !important;
  padding-block: 0 !important;
}}
/* 分类导航改用 Streamlit segmented_control，不再渲染 Radio 圆点 */
div[data-testid="stSegmentedControl"] [role="group"] {{
  display:flex !important;
  flex-wrap:nowrap !important;
  width:100% !important;
  gap:4px !important;
}}
div[data-testid="stSegmentedControl"] button {{
  flex:1 1 auto !important;
  min-width:0 !important;
  white-space:nowrap !important;
  padding-left:8px !important;
  padding-right:8px !important;
}}
@media(max-width:700px) {{ .gt-analysis-metrics {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
</style>
""")

with st.container(border=True, key="requirement-detail-card"):
    title_col, version_col = st.columns([4.5, 0.6], vertical_alignment="center")
    with title_col:
        st.markdown(
            f'<div class="gt-detail-title">▤ {html.escape(str(default_version.get("document_name") or "未命名文档"))}</div>',
            unsafe_allow_html=True,
        )
    with version_col:
        selected_version_label = st.selectbox(
            "当前版本",
            options=list(version_map.keys()),
            index=list(version_map.keys()).index(default_version_label),
            key=f"requirement_detail_version_{project_id}_{document_key}",
            label_visibility="collapsed",
        )
    current = version_map[selected_version_label]
    name = str(current.get("document_name") or "未命名文档")
    current_version_status = (
        "已删除" if current.get("is_deleted")
        else "当前有效版本" if current.get("is_active")
        else "历史版本"
    )
    summary_text = (
        f"所属项目：{project_name}　·　版本状态：{current_version_status}　·　"
        f"创建时间：{current.get('created_at') or '暂无'}　·　历史版本：{len(versions)} 个"
    )
    st.html(f'<div class="gt-detail-sub">{html.escape(summary_text)}</div>')

doc_id_col, analysis_action_col, test_point_action_col, original_action_col = st.columns([5, 2, 1.3, 1.5], vertical_alignment="center")
with doc_id_col:
    st.caption(f"文档标识：{document_key}")
current_analyses = list_requirement_analyses(
    project_id=str(project_id), document_id=str(current.get("id"))
)
@st.dialog(" ", width="small", dismissible=False)
def run_requirement_analysis_dialog(document_id: str, job_id: str, content: str) -> None:
    """在居中弹窗中展示 AI 分析动效，并执行当前需求版本的结构化分析。"""
    st.html("""
    <style>
    /* 强制 Loading 弹窗在视口内水平、垂直居中 */
    [data-testid="stDialog"] {
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        min-height: 100vh;
    }
    [data-testid="stDialog"] [role="dialog"] {
        margin: auto !important;
    }
    [data-testid="stDialog"] [data-testid="stDialogContent"] {
        padding-top: 1.25rem;
    }
    .gt-ai-loading {
        display:flex; flex-direction:column; align-items:center;
        text-align:center; padding:12px 8px 18px; gap:12px;
    }
    .gt-ai-orbit {
        width:76px; height:76px; border-radius:24px;
        display:flex; align-items:center; justify-content:center;
        position:relative; color:#FFFFFF;
        background:linear-gradient(145deg,#347FCB,#6858C8);
        box-shadow:0 10px 28px rgba(72,105,190,.25);
        animation:gt-ai-breathe 2.2s ease-in-out infinite;
    }
    .gt-ai-orbit:before, .gt-ai-orbit:after {
        content:""; position:absolute; border:1px solid rgba(82,137,214,.35);
        border-radius:50%; inset:-8px;
        animation:gt-ai-orbit 3.2s linear infinite;
    }
    .gt-ai-orbit:after {
        inset:-15px; border-color:rgba(126,104,211,.2);
        animation-direction:reverse; animation-duration:4.5s;
    }
    .gt-ai-brain { font-size:34px; line-height:1; }
    .gt-ai-title { color:#273449; font-size:18px; font-weight:750; letter-spacing:.2px; }
    .gt-ai-desc { color:#7B8798; font-size:13px; line-height:1.75; max-width:330px; }
    .gt-ai-dots { display:flex; align-items:center; gap:6px; padding:2px 0 4px; }
    .gt-ai-dots span {
        width:6px; height:6px; border-radius:50%; background:#6688D4;
        animation:gt-ai-dot 1.2s ease-in-out infinite;
    }
    .gt-ai-dots span:nth-child(2) { animation-delay:.16s; }
    .gt-ai-dots span:nth-child(3) { animation-delay:.32s; }
    .gt-ai-note {
        color:#929BAB; font-size:11px; background:#F5F7FB;
        border-radius:7px; padding:7px 12px; width:100%; box-sizing:border-box;
    }
    @keyframes gt-ai-breathe {
        0%,100% { transform:translateY(0) scale(1); box-shadow:0 10px 28px rgba(72,105,190,.22); }
        50% { transform:translateY(-3px) scale(1.035); box-shadow:0 14px 34px rgba(72,105,190,.32); }
    }
    @keyframes gt-ai-orbit { from { transform:rotate(0deg); } to { transform:rotate(360deg); } }
    @keyframes gt-ai-dot { 0%,60%,100% { opacity:.35; transform:translateY(0); } 30% { opacity:1; transform:translateY(-4px); } }
    @media(prefers-reduced-motion:reduce) {
        .gt-ai-orbit, .gt-ai-orbit:before, .gt-ai-orbit:after, .gt-ai-dots span { animation:none; }
    }
    </style>
    <div class="gt-ai-loading">
      <div class="gt-ai-orbit"><span class="gt-ai-brain">🧠</span></div>
      <div class="gt-ai-title">AI 正在分析需求</div>
      <div class="gt-ai-desc">正在理解需求文档、识别业务逻辑并提取关键规则，请稍候...</div>
      <div class="gt-ai-dots"><span></span><span></span><span></span></div>
      <div class="gt-ai-note">分析过程中请勿重复提交 · 完成后将自动保存结果</div>
    </div>
    """)

    try:
        result = analyze_requirement(content)
        analysis_data = result.model_dump(mode="json")
        if not isinstance(analysis_data, dict):
            raise ValueError("分析结果格式异常，未生成有效的结构化数据。")

        create_requirement_analysis(
            project_id=str(project_id),
            document_id=document_id,
            module=analysis_data.get("module") or "未命名模块",
            summary=analysis_data.get("summary") or "",
            analysis_data=analysis_data,
            job_id=job_id,
        )
        st.toast("需求分析结果已成功保存。", icon="✅")
        st.rerun()
    except Exception as exc:
        try:
            finish_requirement_analysis_job(
                job_id,
                status="failed",
                error_message=str(exc),
            )
        except Exception:
            pass
        st.error(f"需求分析或自动保存失败：{exc}")
        st.caption("本次任务已释放，可以关闭窗口后重新尝试。")


with test_point_action_col:
    active_analysis = next(
        (item for item in current_analyses if item.get("is_active")),
        None,
    )
    selected_document_id = str(current.get("id") or "")
    selected_analysis_id = str(active_analysis.get("id") or "") if active_analysis else ""
    active_analysis_data = (
        active_analysis.get("analysis_data") or {}
        if active_analysis
        else {}
    )
    if not isinstance(active_analysis_data, dict):
        active_analysis_data = {}
    active_analysis_summary = str(
        (
            active_analysis.get("summary")
            if active_analysis
            else ""
        )
        or active_analysis_data.get("summary")
        or ""
    ).strip()
    has_valid_analysis_content = bool(
        active_analysis
        and (
            active_analysis_summary
            or any(
                isinstance(active_analysis_data.get(key), list)
                and bool(active_analysis_data.get(key))
                for key in (
                    "business_rules",
                    "preconditions",
                    "states",
                    "numeric_constraints",
                    "exception_cases",
                    "open_questions",
                )
            )
        )
    )
    # 仅在当前需求版本存在有效的结构化分析内容时显示查看测试点入口。
    if has_valid_analysis_content:
        # 使用页面链接进行站内导航，让浏览器保留可返回的页面历史；
        # 测试点详情页通过 URL 参数恢复当前需求版本和分析记录范围。
        st.page_link(
            "pages/07_测试点详情.py",
            label="查看测试点",
            icon=":material/list_alt:",
            width="stretch",
            query_params={
                "tp_project_id": str(project_id),
                "tp_document_id": selected_document_id,
                "tp_analysis_id": selected_analysis_id,
                "tp_filter_by_analysis": "1",
            },
        )
with original_action_col:
    if st.button(
        "查看原文",
        key="view_original_document",
        type="primary",
        icon=":material/description:",
        width="stretch",
    ):
        st.session_state["show_original_document_dialog"] = True
def render_original_preview(document: dict, key_suffix: str) -> None:
    """优先预览原始文件；旧版本没有原文件时回退到解析文本。"""
    file_path = document.get("file_path")
    try:
        original_bytes = read_original_document(file_path)
    except Exception as exc:
        st.error(f"读取原始文档失败：{exc}")
        original_bytes = None

    if original_bytes:
        file_name = Path(file_path).name
        st.download_button(
            "下载原始文档",
            data=original_bytes,
            file_name=file_name,
            mime={
                "pdf": "application/pdf",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "md": "text/markdown",
                "txt": "text/plain",
            }.get(Path(file_path).suffix.lower().lstrip("."), "application/octet-stream"),
            key=f"download_original_{key_suffix}",
        )

        suffix = Path(file_path).suffix.lower()
        if suffix == ".pdf":
            encoded = base64.b64encode(original_bytes).decode("ascii")
            st.components.v1.html(
                f'<iframe src="data:application/pdf;base64,{encoded}" '
                'width="100%" height="850" style="border:1px solid #E5E7EB;border-radius:8px;"></iframe>',
                height=870,
                scrolling=True,
            )
        elif suffix == ".docx":
            try:
                import mammoth

                def image_to_data_uri(image):
                    with image.open() as image_file:
                        encoded = base64.b64encode(image_file.read()).decode("ascii")
                    return {"src": f"data:{image.content_type};base64,{encoded}"}

                result = mammoth.convert_to_html(
                    BytesIO(original_bytes),
                    convert_image=mammoth.images.img_element(image_to_data_uri),
                )
                preview_html = result.value
                st.components.v1.html(
                    f"""
                    <div style="font-family:Arial,'Microsoft YaHei',sans-serif;color:#242424;
                                line-height:1.75;padding:24px;background:#fff;">
                    <style>
                      h1,h2,h3,h4 {{ color:#222; margin:1.2em 0 .55em; }}
                      p {{ margin:.55em 0; }}
                      table {{ border-collapse:collapse;width:100%;margin:1em 0; }}
                      td,th {{ border:1px solid #D1D5DB;padding:7px 10px;vertical-align:top; }}
                      img {{ max-width:100%;height:auto; }}
                      blockquote {{ border-left:3px solid #CBD5E1;padding-left:14px;color:#64748B; }}
                    </style>
                    {preview_html}
                    </div>
                    """,
                    height=850,
                    scrolling=True,
                )
                if result.messages:
                    st.caption("部分 Word 特殊样式可能无法完全还原；可下载原始文件查看完整排版。")
            except ImportError:
                st.warning("Word 在线预览组件尚未安装，请下载原始 DOCX 查看完整排版。")
            except Exception as exc:
                st.warning(f"Word 在线预览失败：{exc}，可下载原始文件查看。")
        elif suffix == ".md":
            from core.document_parser import _decode_text
            st.markdown(_decode_text(original_bytes))
        elif suffix == ".txt":
            from core.document_parser import _decode_text
            st.code(_decode_text(original_bytes), language="text")
        return

    st.info("该历史版本尚未保存原始文件，以下显示当时提取的文本内容。")
    content = document.get("parsed_content") or ""
    if content:
        st.text_area(
            "解析文本内容",
            value=content,
            height=520,
            disabled=True,
            label_visibility="collapsed",
            key=f"parsed_fallback_{key_suffix}",
        )
    else:
        st.info("当前版本没有可展示的解析正文。")



def _display_value(value) -> str:
    if isinstance(value, (dict, list)):
        return str(value)
    return str(value)


def _render_analysis_items(values, label: str, item_prefix: str = "") -> None:
    if not isinstance(values, list) or not values:
        return
    st.markdown(f"**{label}**")
    for index, value in enumerate(values, start=1):
        if isinstance(value, dict):
            title = (
                value.get("rule_id")
                or value.get("name")
                or value.get("title")
                or f"{item_prefix}{index:03d}"
            )
            body = (
                value.get("rule_text")
                or value.get("description")
                or value.get("text")
                or value.get("question")
                or ""
            )
            status_value = value.get("status")
            status_html = (
                f'<span class="gt-analysis-tag">{html.escape(str(status_value))}</span>'
                if status_value else ""
            )
            st.markdown(
                f"""
                <div class="gt-analysis-item">
                  <div class="gt-analysis-item-head">
                    <strong>{html.escape(str(title))}</strong>{status_html}
                  </div>
                  {f'<div class="gt-analysis-item-body">{html.escape(str(body))}</div>' if body else ''}
                  {f'<div class="gt-analysis-source">需求依据：{html.escape(str(value.get("source_text")))}</div>' if value.get("source_text") else ''}
                  {f'<div class="gt-analysis-source">{html.escape(str(value.get("unit") or ""))}</div>' if value.get("unit") else ''}
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="gt-analysis-item">{html.escape(_display_value(value))}</div>',
                unsafe_allow_html=True,
            )


def _analysis_text(item, *keys) -> str:
    if not isinstance(item, dict):
        return str(item or "")
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def _render_tapd_table(headers: list[str], rows: list[list[str]], widths: list[str] | None = None) -> None:
    """使用业务规则统一的 TAPD 风格表格展示分析内容。"""
    if not rows:
        st.info("暂无可展示内容。")
        return
    header_html = "".join(f"<th>{html.escape(str(header))}</th>" for header in headers)
    body_html = "".join(
        "<tr>" + "".join(
            f'<td class="gt-rule-table-cell">{html.escape(str(cell or ""))}</td>'
            for cell in row
        ) + "</tr>"
        for row in rows
    )
    colgroup = ""
    if widths:
        colgroup = "<colgroup>" + "".join(
            f'<col style="width:{width}">' for width in widths
        ) + "</colgroup>"
    st.html("""
    <style>
    .gt-rule-tapd-wrap { width:100%; overflow-x:auto; border:1px solid #E5E7EB; border-radius:8px; background:#FFFFFF; }
    .gt-rule-tapd-table { width:100%; border-collapse:separate; border-spacing:0; table-layout:fixed; color:#303133; font-size:13px; }
    .gt-rule-tapd-table thead th { height:42px; padding:0 14px; text-align:left; white-space:nowrap; color:#606266; background:#F5F7FA; border-bottom:1px solid #E4E7ED; font-weight:600; }
    .gt-rule-tapd-table tbody td { padding:11px 14px; border-bottom:1px solid #EBEEF5; vertical-align:top; background:#FFFFFF; line-height:1.65; overflow-wrap:anywhere; white-space:pre-wrap; }
    .gt-rule-tapd-table tbody tr:last-child td { border-bottom:0; }
    .gt-rule-tapd-table tbody tr:hover td { background:#F8FAFD; }
    .gt-rule-tapd-table tbody td:first-child { color:#5D50A8; font-weight:600; }
    @media(max-width:760px) { .gt-rule-tapd-table { min-width:680px; } }
    </style>
    """)
    st.html(
        '<div class="gt-rule-tapd-wrap"><table class="gt-rule-tapd-table">'
        + colgroup + "<thead><tr>" + header_html + "</tr></thead>"
        + "<tbody>" + body_html + "</tbody></table></div>"
    )


def _render_analysis_card(title: str, body: str, status: str = "", source: str = "", prefix: str = "") -> None:
    status_html = (
        f'<span class="gt-analysis-tag">{html.escape(status)}</span>'
        if status else ""
    )
    st.markdown(
        f"""
        <div class="gt-analysis-item">
          <div class="gt-analysis-item-head">
            <span class="gt-rule-id">{html.escape(prefix or title)}</span>
            <strong>{html.escape(title if prefix else "")}</strong>
            {status_html}
          </div>
          <div class="gt-analysis-item-body">{html.escape(body or "暂无详细描述")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )




def render_unanalyzed_requirement(document: dict) -> None:
    """当前文档版本没有有效分析记录时显示明确提示。"""
    document_id = str(document.get("id") or "").strip()
    content = str(document.get("parsed_content") or "")
    if not document_id:
        st.warning("当前文档版本缺少关联 ID，无法执行结构化需求分析。")
        return
    if not content.strip():
        st.warning("当前文档版本没有可用于分析的解析文本，请检查原始文档内容。")
        return
    st.info(
        "当前需求版本尚未生成有效的需求分析。请先核对当前版本的需求内容，确认无误后启动 AI 结构化分析流程。系统将根据当前版本内容生成需求分析结果。"
    )
    # 读取上一次运行时的确认状态，使确认勾选框可以显示在启动按钮下方。
    analysis_confirm_key = f"detail_analysis_confirmed_{document_id}"
    analysis_confirmed = bool(st.session_state.get(analysis_confirm_key, False))
    if st.button(
        "开始 AI 结构化分析",
        type="primary",
        width="stretch",
        key=f"detail_run_analysis_{document_id}",
        disabled=not analysis_confirmed or not content.strip(),
    ):
        try:
            job_id = acquire_requirement_analysis_job(
                project_id=str(project_id),
                document_id=document_id,
            )
            if not job_id:
                st.warning("当前需求版本已有分析任务正在执行，请稍后刷新页面查看结果。")
            else:
                run_requirement_analysis_dialog(
                    document_id=document_id,
                    job_id=job_id,
                    content=content,
                )
        except Exception as exc:
            st.error(f"无法启动需求分析任务：{exc}")

    st.checkbox(
        "我已核验当前需求版本内容，并确认以此版本启动 AI 结构化分析。",
        key=analysis_confirm_key,
    )

def _question_identity(item) -> str:
    """为分析记录中的待确认点生成稳定标识，不修改 AI 原始数据。"""
    if isinstance(item, dict):
        explicit_id = item.get("question_id") or item.get("id")
        if explicit_id:
            return str(explicit_id)
    serialized = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:24]


def _save_question_resolution(analysis_id: str, question_id: str, resolution: str) -> None:
    """保存待确认问题的确认内容。"""
    try:
        save_question_resolution(
            analysis_id=analysis_id,
            question_id=question_id,
            resolution=resolution.strip(),
        )
        st.toast("确认内容已保存。", icon="✅")
        st.rerun()
    except Exception as exc:
        st.error(f"保存确认内容失败：{exc}")


@st.dialog("编辑确认内容", width="medium")
def edit_question_resolution_dialog(
    analysis_id: str,
    question_id: str,
    current_resolution: str,
) -> None:
    """在弹窗中编辑并保存待确认问题的确认内容。"""
    edited_resolution = st.text_area(
        "确认内容",
        value=current_resolution,
        key=f"question_resolution_dialog_input_{analysis_id}_{question_id}",
        height=180,
        placeholder="请输入确认内容",
        label_visibility="collapsed",
    )
    save_col, cancel_col = st.columns(2, gap="small")
    with save_col:
        if st.button(
            "保存",
            key=f"question_resolution_dialog_save_{analysis_id}_{question_id}",
            type="primary",
            width="stretch",
        ):
            _save_question_resolution(
                analysis_id,
                question_id,
                edited_resolution,
            )
    with cancel_col:
        if st.button(
            "取消",
            key=f"question_resolution_dialog_cancel_{analysis_id}_{question_id}",
            width="stretch",
        ):
            st.rerun()


def render_requirement_analysis(document: dict, section_title: str = "需求结构化分析") -> None:
    """以可筛选的工作台形式展示当前文档版本已保存的分析结果。"""
    document_id = str(document.get("id") or "").strip()
    if not document_id:
        st.info("当前文档版本缺少关联 ID，无法定位已保存的分析结果。")
        return

    try:
        analyses = list_requirement_analyses(
            project_id=str(project_id),
            document_id=document_id,
        )
    except Exception as exc:
        st.error(f"读取已保存的需求分析结果失败：{exc}")
        return

    if not analyses:
        render_unanalyzed_requirement(document)
        return

    # 需求详情仅展示当前最新有效分析，不展示历史分析记录。
    active_analyses = [item for item in analyses if bool(item.get("is_active"))]
    if not active_analyses:
        st.warning(
            "当前需求版本暂无有效的需求分析，请点击页面上方的「重新结构化分析」生成当前有效的分析结果。"
        )
        return

    analyses = active_analyses[:1]

    category_labels = {
        "summary": "需求概述",
        "business_rules": "业务规则",
        "preconditions": "前置条件",
        "states": "涉及状态",
        "numeric_constraints": "数值约束",
        "exception_cases": "异常情况",
        "open_questions": "待确认问题",
    }

    for record_index, analysis in enumerate(analyses, start=1):
        data = analysis.get("analysis_data") or {}
        if not isinstance(data, dict):
            st.warning("该条分析记录的数据格式异常，暂时无法展示。")
            continue

        module = str(analysis.get("module") or data.get("module") or "未命名模块")
        analysis_is_active = bool(analysis.get("is_active"))
        summary = str(analysis.get("summary") or data.get("summary") or "")
        groups = {
            "summary": summary,
            "business_rules": data.get("business_rules") or [],
            "preconditions": data.get("preconditions") or [],
            "states": data.get("states") or [],
            "numeric_constraints": data.get("numeric_constraints") or [],
            "exception_cases": data.get("exception_cases") or [],
            "open_questions": data.get("open_questions") or [],
        }
        counts = {
            key: (1 if value else 0) if key == "summary" else len(value) if isinstance(value, list) else 0
            for key, value in groups.items()
        }

        metric_cols = st.columns(4)
        metric_items = [
            ("open_questions", "待确认问题"),
            ("business_rules", "业务规则"),
            ("preconditions", "前置条件"),
            ("numeric_constraints", "数值约束"),
        ]
        for col, (key, label) in zip(metric_cols, metric_items):
            with col:
                safe_label = html.escape(str(label))
                safe_value = html.escape(str(counts[key]))
                st.html(f"""
                <div class="gt-analysis-stat">
                    <div class="gt-analysis-stat-label">{safe_label}</div>
                    <div class="gt-analysis-stat-value">{safe_value}</div>
                </div>
                """)

        available = [key for key in category_labels if counts[key] > 0]
        if not available:
            st.info("该分析记录暂无可展示内容。")
            st.markdown('<div style="height:16px"></div>', unsafe_allow_html=True)
            continue

        nav_labels = [category_labels[key] for key in available]
        selected_label = st.segmented_control(
            "分析内容导航",
            options=nav_labels,
            selection_mode="single",
            default=nav_labels[0],
            key=f"analysis_nav_{document_id}_{record_index}_{section_title}",
            label_visibility="collapsed",
            width="stretch",
        )
        # segmented_control 在部分 Streamlit 版本或旧 session_state 状态下可能返回 None，
        # 先校验当前选择，避免 None 被传入 list.index() 导致页面崩溃。
        if selected_label not in nav_labels:
            selected_label = nav_labels[0]
        selected_key = available[nav_labels.index(selected_label)]
        st.markdown(
            f'<div class="gt-analysis-group-title">{category_labels[selected_key]}</div>',
            unsafe_allow_html=True,
        )

        if selected_key == "summary":
            st.markdown(
                f'<div class="gt-analysis-summary">{html.escape(summary)}</div>',
                unsafe_allow_html=True,
            )

        elif selected_key == "business_rules":
            rules = groups["business_rules"]
            keyword = st.text_input(
                "搜索业务规则",
                placeholder="输入规则编号、内容或需求依据",
                key=f"analysis_rule_search_{document_id}_{record_index}_{section_title}",
            ).strip().lower()

            matched_rules = []
            for idx, rule in enumerate(rules, start=1):
                rule_id = _analysis_text(rule, "rule_id") or f"BR-{idx:03d}"
                body = _analysis_text(rule, "rule_text", "description", "text") if isinstance(rule, dict) else str(rule)
                source = _analysis_text(rule, "source_text")
                if keyword and keyword not in f"{rule_id} {body} {source}".lower():
                    continue
                matched_rules.append([rule_id, body or "暂无规则内容"])

            st.caption(f"显示 {len(matched_rules)} / {len(rules)} 条业务规则")
            _render_tapd_table(["规则编号", "业务规则"], matched_rules, ["16%", "84%"])

        elif selected_key == "numeric_constraints":
            rows = []
            for idx, item in enumerate(groups[selected_key], start=1):
                if isinstance(item, dict):
                    rows.append([
                        _analysis_text(item, "name") or f"NC-{idx:03d}",
                        _display_value(item.get("value", "")),
                        _analysis_text(item, "unit"),
                        _analysis_text(item, "description"),
                    ])
                else:
                    rows.append([f"NC-{idx:03d}", _display_value(item), "", ""])
            _render_tapd_table(["参数", "数值", "单位", "说明"], rows, ["22%", "16%", "12%", "50%"])

        else:
            values = groups[selected_key]
            question_resolutions = (
                list_question_resolutions(str(analysis.get("id") or ""))
                if selected_key == "open_questions" else {}
            )
            if selected_key == "preconditions" or selected_key == "states" or selected_key == "exception_cases":
                prefix = {"preconditions": "PRE", "states": "ST", "exception_cases": "EX"}[selected_key]
                label = {"preconditions": "前置条件", "states": "涉及状态", "exception_cases": "异常状态"}[selected_key]
                table_rows = []
                for idx, item in enumerate(values, start=1):
                    body = _analysis_text(item, "rule_text", "description", "text", "name", "question") if isinstance(item, dict) else str(item)
                    table_rows.append([f"{prefix}-{idx:03d}", body or "暂无内容"])
                _render_tapd_table(["编号", label], table_rows, ["16%", "84%"])

            elif selected_key == "open_questions":
                all_questions = []
                for idx, item in enumerate(values, start=1):
                    body = _analysis_text(item, "question", "text", "description") if isinstance(item, dict) else str(item)
                    body = body or "暂无问题描述"
                    question_id = _question_identity(item)
                    resolution_record = question_resolutions.get(question_id, {})
                    resolution = str(resolution_record.get("resolution") or "").strip()
                    all_questions.append({
                        "index": idx,
                        "body": body,
                        "question_id": question_id,
                        "resolution": resolution,
                    })

                with st.container(key="pending-question-table"):
                    pending_count = sum(1 for row in all_questions if not row["resolution"])
                    st.caption(f"共 {len(all_questions)} 条问题，其中 {pending_count} 条待确认")
                    # 提示文字与表格之间保留与业务规则列表一致的间距。
                    st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)
                    with st.container(key="pending-question-table-grid"):
                        # 待确认问题列表增加独立操作列，确认内容仅展示，不再通过点击内容直接编辑。
                        header_cols = st.columns([1.0, 4.0, 4.5, 1.2], gap=None)
                        for col, label in zip(
                            header_cols,
                            ["问题编号", "待确认问题", "确认内容", "操作"],
                        ):
                            with col:
                                st.markdown(
                                    f'<div class="gt-question-table-head">{label}</div>',
                                    unsafe_allow_html=True,
                                )
    
                        if not all_questions:
                            st.info("当前没有待确认问题。")
                        for row in all_questions:
                            analysis_id = str(analysis.get("id") or "")
                            question_id = row["question_id"]
                            with st.container(key=f"pending-question-row-{question_id}"):
                                number_col, content_col, resolution_col, action_col = st.columns(
                                    [1.0, 4.0, 4.5, 1.2],
                                    gap=0,
                                    vertical_alignment="center",
                                )
                                with number_col:
                                    st.markdown(
                                        f'<div class="gt-question-table-cell gt-question-table-number">Q-{row["index"]:03d}</div>',
                                        unsafe_allow_html=True,
                                    )
                                with content_col:
                                    st.markdown(
                                        f'<div class="gt-question-table-cell">{html.escape(row["body"])}</div>',
                                        unsafe_allow_html=True,
                                    )
                                with resolution_col:
                                    resolution_text = html.escape(row["resolution"] or "-").replace("\n", "<br>")
                                    st.markdown(
                                        f'<div class="gt-question-table-cell">{resolution_text}</div>',
                                        unsafe_allow_html=True,
                                    )
                                with action_col:
                                    if st.button(
                                        "编辑",
                                        key=f"question_resolution_edit_{analysis_id}_{question_id}",
                                        width="stretch",
                                    ):
                                        edit_question_resolution_dialog(
                                            analysis_id,
                                            question_id,
                                            row["resolution"],
                                        )


            for idx, item in enumerate(values, start=1):
                if selected_key in {"open_questions", "preconditions", "states", "exception_cases"}:
                    continue

                title = (
                    _analysis_text(item, "rule_id", "name", "title")
                    if isinstance(item, dict) else ""
                ) or f"{selected_key[:3].upper()}-{idx:03d}"
                body = _analysis_text(item, "rule_text", "description", "text", "question") if isinstance(item, dict) else str(item)
                status = _analysis_text(item, "status") if isinstance(item, dict) else ""
                source = _analysis_text(item, "source_text") if isinstance(item, dict) else ""
                _render_analysis_card(title, body, status, source, title)

        st.markdown('<div style="height:16px"></div>', unsafe_allow_html=True)



render_requirement_analysis(current)



@st.dialog("原始需求文档", width="large")
def show_original_document_dialog():
    st.caption("这里展示当前版本上传时保存的原始文件；如需保留完整排版，可下载原文件查看。")
    render_original_preview(
        current,
        f"dialog_{current.get('id') or current.get('version') or 'latest'}",
    )


if st.session_state.pop("show_original_document_dialog", False):
    show_original_document_dialog()

