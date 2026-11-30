import html
import streamlit as st

from database.connection import get_connection
from database.repositories.project_repository import get_project, update_project, archive_project, restore_project


st.html("""
<style>
.detail-section-title{color:#1E293B;font-size:18px;font-weight:750;margin:0 0 5px}
.detail-section-desc{color:#64748B;font-size:12px;line-height:1.7;margin-bottom:16px}
.detail-metric-card{display:flex;align-items:center;gap:14px;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;padding:18px 17px;min-height:108px;height:100%;box-shadow:0 2px 8px rgba(30,41,59,.035);transition:border-color .18s ease,box-shadow .18s ease,transform .18s ease}
.detail-metric-card:hover{border-color:#BFDBFE;box-shadow:0 5px 16px rgba(30,41,59,.07);transform:translateY(-2px)}
.detail-metric-icon{display:flex;align-items:center;justify-content:center;flex:0 0 44px;width:44px;height:44px;border-radius:12px;background:#EFF6FF;font-size:21px}
.detail-metric-content{min-width:0}
.detail-metric-label{color:#64748B;font-size:13px;font-weight:650;margin-bottom:8px;line-height:1.5}
.detail-metric-value{color:#1E293B;font-size:29px;font-weight:800;line-height:1.15;font-variant-numeric:tabular-nums}
@media(max-width:700px){.detail-metric-card{padding:15px}.detail-metric-value{font-size:25px}.detail-metric-icon{flex-basis:40px;width:40px;height:40px}}
.project-name{color:#1E293B;font-size:22px;font-weight:800;margin-bottom:10px;overflow-wrap:anywhere}
.project-description{color:#64748B;font-size:13px;line-height:1.8;margin-top:12px}
.project-meta{color:#64748B;font-size:12px;line-height:1.9}
.status-pill{display:inline-block;border-radius:20px;padding:4px 10px;font-size:11px;font-weight:700}
.status-active{color:#15803D;background:#DCFCE7}
.status-archived{color:#475569;background:#F1F5F9}
.relation-card{background:#fff;border:1px solid #E2E8F0;border-radius:12px;padding:18px;min-height:145px;box-shadow:0 2px 8px rgba(30,41,59,.035)}
.relation-title{color:#1E293B;font-size:14px;font-weight:750;margin-bottom:12px}
.relation-value{color:#1E293B;font-size:24px;font-weight:800;margin-bottom:5px}
.relation-note{color:#64748B;font-size:12px;line-height:1.7}
/* 项目详情基本信息卡片：覆盖 Streamlit 边框容器及内部内容层 */
div[data-testid="stVerticalBlockBorderWrapper"]:has([class*="st-key-project_detail_card_"]),
[class*="st-key-project_detail_card_"]{
    background-color:#FFFFFF!important;
    border:1px solid #E2E8F0!important;
    border-radius:12px!important;
    padding:18px 20px!important;
    box-shadow:0 2px 8px rgba(30,41,59,.05)!important;
}
div[data-testid="stVerticalBlockBorderWrapper"]:has([class*="st-key-project_detail_card_"])>div,
[class*="st-key-project_detail_card_"]>div,
[class*="st-key-project_detail_card_"] [data-testid="stVerticalBlock"]{
    background-color:#FFFFFF!important;
}
</style>
""")


@st.dialog("归档项目")
def archive_project_dialog(current_project: dict) -> None:
    """确认后归档当前项目。"""
    st.warning(
        f"确定要归档项目「{current_project.get('name') or '未命名项目'}」吗？"
    )
    st.caption("归档不会删除项目数据；归档后项目将进入只读状态。")
    confirm_col, cancel_col = st.columns(2)
    with confirm_col:
        if st.button("确认归档", key="detail_confirm_archive", type="primary", width="stretch"):
            try:
                result = archive_project(current_project["id"])
                if result:
                    st.success("项目归档成功！")
                    st.rerun()
                else:
                    st.warning("项目不存在或已经归档。")
            except Exception as exc:
                st.error(f"归档项目失败：{exc}")
    with cancel_col:
        if st.button("取消", key="detail_cancel_archive", width="stretch"):
            st.rerun()


@st.dialog("恢复项目")
def restore_project_dialog(current_project: dict) -> None:
    """确认后恢复已归档项目。"""
    st.warning(
        f"确定要恢复项目「{current_project.get('name') or '未命名项目'}」吗？"
    )
    st.caption("恢复后项目将重新变为可管理状态，可继续维护需求、测试点和测试用例。")
    confirm_col, cancel_col = st.columns(2)
    with confirm_col:
        if st.button("确认恢复", key="detail_confirm_restore", type="primary", width="stretch"):
            try:
                result = restore_project(current_project["id"])
                if result:
                    st.success("项目恢复成功！")
                    st.rerun()
                else:
                    st.warning("项目不存在或当前并非归档状态。")
            except Exception as exc:
                st.error(f"恢复项目失败：{exc}")
    with cancel_col:
        if st.button("取消", key="detail_cancel_restore", width="stretch"):
            st.rerun()


@st.dialog("编辑项目")
def edit_project_dialog(current_project: dict) -> None:
    """在项目详情页弹出面板中编辑当前项目资料。"""
    with st.form("detail_edit_project_form"):
        edit_name = st.text_input(
            "项目名称",
            value=current_project.get("name") or "",
            help="项目名称不能为空。",
        )
        edit_description = st.text_area(
            "项目描述",
            value=current_project.get("description") or "",
            height=140,
            help="可以填写游戏背景、玩法和测试范围。",
        )
        st.caption("修改项目资料不会改变已有需求、测试点和测试用例。")
        submitted = st.form_submit_button(
            "保存修改",
            type="primary",
            width="stretch",
        )

    if submitted:
        if not edit_name.strip():
            st.error("项目名称不能为空。")
            return

        try:
            updated = update_project(
                project_id=current_project["id"],
                name=edit_name.strip(),
                description=edit_description,
            )
            if updated:
                st.success("项目资料修改成功！")
                st.rerun()
            else:
                st.warning("项目不存在或没有完成修改。")
        except Exception as exc:
            st.error(f"修改项目失败：{exc}")


def load_project_statistics(project_id: str) -> dict:
    """按项目真实外键关系统计需求分析、测试点和审核通过的测试用例。"""
    with get_connection() as conn:
        requirement_count = conn.execute(
            "SELECT COUNT(*) FROM requirement_analyses WHERE project_id = ?",
            (project_id,),
        ).fetchone()[0]
        test_point_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM test_points tp
            JOIN generation_batches gb ON gb.id = tp.batch_id
            WHERE gb.project_id = ? AND tp.is_deleted = 0
            """,
            (project_id,),
        ).fetchone()[0]
        approved_case_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM test_case_candidates tc
            JOIN test_case_generation_batches cb ON cb.id = tc.batch_id
            WHERE cb.project_id = ? AND tc.manual_review_status = 'approved'
            """,
            (project_id,),
        ).fetchone()[0]
        case_analysis_count = conn.execute(
            """
            SELECT COUNT(DISTINCT cb.requirement_analysis_id)
            FROM test_case_generation_batches cb
            JOIN test_case_candidates tc ON tc.batch_id = cb.id
            WHERE cb.project_id = ?
            """,
            (project_id,),
        ).fetchone()[0]
        linked_test_point_count = conn.execute(
            """
            SELECT COUNT(DISTINCT bp.test_point_id)
            FROM test_case_generation_batch_points bp
            JOIN test_case_generation_batches cb ON cb.id = bp.batch_id
            JOIN test_points tp ON tp.id = bp.test_point_id
            WHERE cb.project_id = ? AND tp.is_deleted = 0
            """,
            (project_id,),
        ).fetchone()[0]
    return {
        "requirements": requirement_count,
        "test_points": test_point_count,
        "approved_cases": approved_case_count,
        "case_analyses": case_analysis_count,
        "linked_test_points": linked_test_point_count,
    }


# 项目 ID 同时写入 URL，确保刷新页面或复制链接后仍能定位当前项目。
project_id = st.query_params.get("project_id") or st.session_state.get("project_detail_target_id")
if project_id:
    project_id = str(project_id)
    st.session_state["project_detail_target_id"] = project_id
if not project_id:
    st.warning("没有指定项目，请从项目列表进入项目详情。")
    if st.button("返回项目列表"):
        st.switch_page("pages/01_项目列表.py")
    st.stop()

project = get_project(str(project_id))
if project is None:
    st.error("项目不存在或已被删除。")
    if st.button("返回项目列表"):
        st.switch_page("pages/01_项目列表.py")
    st.stop()

is_active = project.get("status") == "active"
status_label = "进行中" if is_active else "已归档"
project_name = html.escape(str(project.get("name") or "未命名项目"))
project_description = html.escape(str(project.get("description") or "暂无项目描述"))

top_left, top_right = st.columns(
    [5, 1],
    vertical_alignment="center",
)
with top_left:
    st.html("""
    <div class="gt-breadcrumb">
        项目中心<span class="gt-breadcrumb-separator">/</span>项目列表
        <span class="gt-breadcrumb-separator">/</span>项目详情
    </div>
    """)
with top_right:
    if st.button("返回项目列表", width="stretch"):
        st.switch_page("pages/01_项目列表.py")

st.markdown(
    '<div class="detail-section-title">📁 项目基本信息</div>'
    '<div class="detail-section-desc">项目身份信息、基础描述与当前状态</div>',
    unsafe_allow_html=True,
)
status_class = "status-active" if is_active else "status-archived"
created_at = html.escape(str(project.get("created_at") or "-"))
updated_at = html.escape(str(project.get("updated_at") or "-"))
archived_at = project.get("archived_at")
archived_html = f'<span>归档时间：{html.escape(str(archived_at))}</span>' if archived_at else ""
with st.container(border=True, key=f"project_detail_card_{project_id}"):
    info_left, info_right = st.columns([5, 2], vertical_alignment="center")
    with info_left:
        st.html(f"""
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
          <div class="gt-card-title" style="margin:0">🎮 {project_name}</div>
          <span class="gt-status {'gt-status-success' if is_active else 'gt-status-neutral'}">● {status_label}</span>
        </div>
        """)
    with info_right:
        if is_active:
            edit_col, archive_col = st.columns(2, gap="small")
            with edit_col:
                if st.button("✏️ 编辑项目", key="detail_edit_project", width="stretch"):
                    edit_project_dialog(project)
            with archive_col:
                if st.button("📦 项目归档", key="detail_archive_project", width="stretch"):
                    archive_project_dialog(project)
        else:
            _, restore_col = st.columns(2, gap="small")
            with restore_col:
                if st.button("♻️ 恢复项目", key="detail_restore_project", width="stretch"):
                    restore_project_dialog(project)
    st.html(f"""
    <div class="gt-card-description">{project_description}</div>
    <div class="gt-info-card-footer">
      <div>项目 ID：{html.escape(str(project.get("id", "-")))}</div>
      <div>创建时间：{created_at}</div>
      <div>最近更新：{updated_at}</div>{f'<div>归档时间：{html.escape(str(archived_at))}</div>' if archived_at else ''}
    </div>
    """)

try:
    stats = load_project_statistics(str(project_id))
except Exception as exc:
    st.error(f"项目统计读取失败：{exc}")
    st.stop()

st.markdown(
    '<div class="detail-section-title">📊 项目测试资产</div>'
    '<div class="detail-section-desc">当前项目已沉淀的需求分析、测试点与审核通过的测试用例</div>',
    unsafe_allow_html=True,
)
metric_items = [
    ("需求分析记录数", stats["requirements"], "📄"),
    ("有效测试点数", stats["test_points"], "🎯"),
    ("审核通过的测试用例数", stats["approved_cases"], "📋"),
]
metric_cols = st.columns(3)
for col, (label, value, icon) in zip(metric_cols, metric_items):
    with col:
        st.html(f"""
        <div class="detail-metric-card">
          <div class="detail-metric-icon">{icon}</div>
          <div class="detail-metric-content">
            <div class="detail-metric-label">{label}</div>
            <div class="detail-metric-value">{value:,}</div>
          </div>
        </div>
        """)
st.caption(
    "统计口径：需求按分析记录计数；测试点排除逻辑删除记录；"
    "测试用例按当前审核通过的候选记录计数，不重复计算版本历史。"
)

st.markdown(
    '<div class="detail-section-title">🔗 需求与测试资产关联</div>'
    '<div class="detail-section-desc">依据现有生成批次与资产关联关系展示，不以数量推断关联</div>',
    unsafe_allow_html=True,
)
relation_cols = st.columns(2)
if stats["requirements"] == 0:
    req_value, req_note = "暂无数据", "当前项目暂无需求分析记录。"
elif stats["case_analyses"] == 0:
    req_value, req_note = "尚未关联", "已有需求分析记录，但尚无关联的测试用例生成记录。"
else:
    req_value, req_note = f'{stats["case_analyses"]:,} 条', "需求分析记录已关联测试用例生成批次。"
if stats["test_points"] == 0:
    point_value, point_note = "暂无数据", "当前项目暂无有效测试点。"
elif stats["linked_test_points"] == 0:
    point_value, point_note = "尚未关联", "已有有效测试点，但尚未关联测试用例生成批次。"
else:
    point_value, point_note = f'{stats["linked_test_points"]:,} 个', "有效测试点已关联测试用例生成批次。"
with relation_cols[0]:
    st.html(f"""
    <div class="relation-card">
      <div class="relation-title">需求分析 → 测试用例生成</div>
      <div class="relation-value">{req_value}</div>
      <div class="relation-note">{req_note}</div>
    </div>
    """)
with relation_cols[1]:
    st.html(f"""
    <div class="relation-card">
      <div class="relation-title">测试点 → 测试用例</div>
      <div class="relation-value">{point_value}</div>
      <div class="relation-note">{point_note}</div>
    </div>
    """)

st.markdown(
    '<div class="detail-section-title">🚀 项目功能入口</div>'
    '<div class="detail-section-desc">直接进入当前项目对应的业务管理页面</div>',
    unsafe_allow_html=True,
)
if not is_active:
    st.info("该项目已归档，当前详情仅供查看。恢复项目后可继续进行管理操作。")
else:
    action_items = [
        ("📄 需求中心", "查看和维护项目需求", "进入需求中心", "detail_documents"),
        ("🎯 测试点管理", "生成、审核和管理测试点", "进入测试点管理", "detail_test_points"),
        ("📋 测试用例管理", "查看和管理测试用例", "进入测试用例管理", "detail_test_cases"),
    ]
    destinations = {
        "detail_documents": ("document_project_id", "pages/02_需求中心.py"),
        "detail_test_points": ("test_point_list_project", "pages/03_测试点中心.py"),
        "detail_test_cases": (None, "pages/04_测试用例中心.py"),
    }
    for start in range(0, len(action_items), 3):
        cols = st.columns(3)
        for col, (title, description, button_label, key) in zip(cols, action_items[start:start + 3]):
            with col:
                with st.container(border=True):
                    st.markdown(f"**{title}**")
                    st.caption(description)
                    if st.button(button_label, key=key, width="stretch"):
                        state_key, page = destinations[key]
                        if state_key:
                            st.session_state[state_key] = str(project_id)
                        st.switch_page(page)
