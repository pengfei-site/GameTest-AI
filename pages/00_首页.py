import plotly.graph_objects as go
import streamlit as st

from database.repositories.dashboard_repository import (
    get_homepage_chart_data,
)

from components.header import render_header


# ============================================================
# 一、首页专属样式
# ============================================================

st.html("""
<style>
.section-title {
    color: #1E293B;
    font-size: 18px;
    font-weight: 750;
    margin-top: 8px;
    margin-bottom: 5px;
}
.section-desc {
    color: #64748B;
    font-size: 12px;
    line-height: 1.7;
    margin-bottom: 17px;
}
.metric-card {
    display: flex;
    align-items: center;
    gap: 14px;
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 18px 17px;
    min-height: 108px;
    box-shadow: 0 2px 8px rgba(30, 41, 59, 0.035);
    transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}
.metric-card:hover {
    border-color: #BFDBFE;
    box-shadow: 0 5px 16px rgba(30, 41, 59, 0.07);
    transform: translateY(-2px);
}
.metric-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 44px;
    width: 44px;
    height: 44px;
    border-radius: 12px;
    background: #EFF6FF;
    font-size: 21px;
}
.metric-content {
    min-width: 0;
}
.metric-label {
    color: #64748B;
    font-size: 13px;
    font-weight: 650;
    margin-bottom: 8px;
    white-space: nowrap;
}
.metric-value {
    color: #1E293B;
    font-size: 29px;
    font-weight: 800;
    line-height: 1.15;
    font-variant-numeric: tabular-nums;
}
.workflow-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 18px 16px;
    min-height: 135px;
    box-shadow: 0 2px 8px rgba(30, 41, 59, 0.035);
    transition: all 0.18s ease;
}
.workflow-card:hover {
    border-color: #BFDBFE;
    transform: translateY(-2px);
}
.workflow-number {
    color: #3B82F6;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.7px;
    margin-bottom: 13px;
}
.workflow-name {
    color: #1E293B;
    font-size: 14px;
    font-weight: 750;
    margin-bottom: 8px;
}
.workflow-desc {
    color: #64748B;
    font-size: 12px;
    line-height: 1.8;
}
.feature-icon {
    width: 42px;
    height: 42px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #EFF6FF;
    border-radius: 11px;
    font-size: 22px;
    margin-bottom: 14px;
}
.feature-name {
    color: #1E293B;
    font-size: 15px;
    font-weight: 750;
    margin-bottom: 7px;
}
.feature-desc {
    color: #64748B;
    font-size: 12px;
    line-height: 1.8;
    min-height: 44px;
    margin-bottom: 12px;
}
.home-footer {
    text-align: center;
    color: #94A3B8;
    font-size: 11px;
    padding: 12px 0;
}
@media (max-width: 700px) {
    .metric-card { padding: 15px; }
    .metric-value { font-size: 25px; }
    .workflow-card { padding: 15px; }
}
</style>
""")


# ============================================================
# 二、统一页面标题
# ============================================================

render_header(
    title="智能游戏测试工作台",
    description="欢迎使用 GameTest AI，从项目管理到 AI 测试用例生成，统一管理游戏测试工作流。",
    breadcrumb=["工作空间", "首页"],
)

# ============================================================
# 三、核心业务统计与图表
# ============================================================

try:
    dashboard_data = get_homepage_chart_data()
    stats = dashboard_data["statistics"]

    metrics = [
        ("游戏项目总数", stats["project_count"], "🎮"),
        ("需求文档数量", stats["document_count"], "📄"),
        ("有效测试点数量", stats["test_point_count"], "🎯"),
        ("测试用例数量", stats["test_case_count"], "📋"),
    ]

    metric_cols = st.columns(4)
    for col, (label, value, icon) in zip(metric_cols, metrics):
        with col:
            st.markdown(
                f"""
                <div class="metric-card">
                    <div class="metric-icon">{icon}</div>
                    <div class="metric-content">
                        <div class="metric-label">{label}</div>
                        <div class="metric-value">{value:,}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.write("")

    st.divider()

    # -------------------- 图表一：项目状态分布 --------------------
    chart_col1, chart_col2 = st.columns(2)

    project_status = dashboard_data["project_status"]
    status_name_map = {"active": "进行中", "archived": "已归档"}
    status_labels_chart = [
        status_name_map.get(item["status"], str(item["status"]))
        for item in project_status
    ]
    status_values = [item["count"] for item in project_status]

    with chart_col1:
        with st.container(border=True):
            st.markdown("**项目状态分布**")
            if sum(status_values) > 0:
                fig = go.Figure(
                    go.Pie(
                        labels=status_labels_chart,
                        values=status_values,
                        hole=0.62,
                        textinfo="label+percent",
                        hovertemplate="%{label}<br>项目数：%{value}<br>占比：%{percent}<extra></extra>",
                        marker={"colors": ["#3B82F6", "#94A3B8", "#8B5CF6", "#06B6D4"]},
                    )
                )
                fig.update_layout(
                    height=310,
                    margin={"l": 10, "r": 10, "t": 20, "b": 10},
                    showlegend=True,
                    legend={"orientation": "h", "y": -0.08},
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            else:
                st.info("暂无项目数据")

    # -------------------- 图表二：测试资产统计 --------------------
    asset_statistics = dashboard_data["asset_statistics"]
    with chart_col2:
        with st.container(border=True):
            st.markdown("**测试资产统计**")
            if asset_statistics:
                asset_names = [item["asset_type"] for item in asset_statistics]
                asset_values = [item["count"] for item in asset_statistics]
                fig = go.Figure(
                    go.Bar(
                        x=asset_names,
                        y=asset_values,
                        marker_color=["#3B82F6", "#06B6D4", "#8B5CF6", "#22C55E"],
                        text=asset_values,
                        textposition="outside",
                        hovertemplate="%{x}<br>数量：%{y:,}<extra></extra>",
                        width=0.25,
                        marker_line_width=0,
                    )
                )
                fig.update_layout(
                    height=310,
                    margin={"l": 15, "r": 15, "t": 25, "b": 20},
                    yaxis={"title": "数量", "rangemode": "tozero", "gridcolor": "#E2E8F0"},
                    xaxis={"title": ""},
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    bargap=0.55,
                    barcornerradius=6,
                )
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            else:
                st.info("暂无测试资产数据")

    # -------------------- 图表三：测试工作流分布 --------------------
    workflow_distribution = dashboard_data["workflow_distribution"]
    with st.container(border=True):
        st.markdown("**测试工作流分布**")
        if workflow_distribution:
            workflow_names = [item["workflow_type"] for item in workflow_distribution]
            workflow_values = [item["count"] for item in workflow_distribution]
            fig = go.Figure(
                go.Bar(
                    x=workflow_values,
                    y=workflow_names,
                    orientation="h",
                    marker_color=["#3B82F6", "#06B6D4", "#8B5CF6"],
                    text=workflow_values,
                    textposition="outside",
                    hovertemplate="%{y}<br>数量：%{x:,}<extra></extra>",
                    marker_line_width=0,
                )
            )
            fig.update_layout(
                height=260,
                margin={"l": 20, "r": 35, "t": 20, "b": 15},
                xaxis={"title": "记录 / 批次数量", "rangemode": "tozero", "gridcolor": "#E2E8F0"},
                yaxis={"title": ""},
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                bargap=0.45,
                barcornerradius=6,
            )
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        else:
            st.info("暂无工作流数据")

except Exception as exc:
    st.error(f"首页统计或图表数据读取失败：{exc}")


st.divider()


# ============================================================
# 四、核心业务工作流
# ============================================================

st.markdown(
    """
    <div class="section-title">🔄 核心业务工作流</div>
    <div class="section-desc">
        从项目创建到测试用例管理，逐步完成智能游戏测试
    </div>
    """,
    unsafe_allow_html=True,
)

workflow = [
    {
        "number": "STEP 01",
        "name": "项目管理",
        "description": "创建游戏项目，维护项目基础信息。",
        "icon": "📁",
    },
    {
        "number": "STEP 02",
        "name": "需求分析",
        "description": "导入需求文档，完成结构化需求分析。",
        "icon": "📄",
    },
    {
        "number": "STEP 03",
        "name": "测试点生成",
        "description": "根据需求内容生成和管理测试点。",
        "icon": "🎯",
    },
    {
        "number": "STEP 04",
        "name": "测试用例生成",
        "description": "根据测试点生成结构化测试用例。",
        "icon": "🧪",
    },
]

workflow_cols = st.columns(4)

for col, item in zip(workflow_cols, workflow):
    with col:
        st.html(
            f"""
            <div class="workflow-card">
                <div class="workflow-number">
                    {item["number"]}
                </div>

                <div class="workflow-name">
                    {item["icon"]} {item["name"]}
                </div>

                <div class="workflow-desc">
                    {item["description"]}
                </div>
            </div>
            """
        )


st.divider()


# ============================================================
# 五、业务功能入口
# ============================================================

st.markdown(
    """
    <div class="section-title">🚀 快捷功能入口</div>
    <div class="section-desc">
        选择业务中心，继续你的游戏测试工作
    </div>
    """,
    unsafe_allow_html=True,
)

features = [
    {
        "title": "项目中心",
        "description": "创建、编辑、查询和归档游戏测试项目。",
        "path": "pages/01_项目列表.py",
        "icon": "📁",
    },
    {
        "title": "需求中心",
        "description": "管理需求文档、结构化需求分析和版本。",
        "path": "pages/02_需求中心.py",
        "icon": "📄",
    },
    {
        "title": "测试点中心",
        "description": "生成、审核和管理 AI 测试点及批次。",
        "path": "pages/03_测试点中心.py",
        "icon": "🎯",
    },
    {
        "title": "测试用例中心",
        "description": "生成和管理结构化游戏测试用例。",
        "path": "pages/04_测试用例中心.py",
        "icon": "📋",
    },
]

for start in range(0, len(features), 2):

    cols = st.columns(2)

    for col, feature in zip(cols, features[start:start + 2]):

        with col:
            with st.container(border=True):

                st.markdown(
                    f"""
                    <div class="feature-icon">
                        {feature["icon"]}
                    </div>

                    <div class="feature-name">
                        {feature["title"]}
                    </div>

                    <div class="feature-desc">
                        {feature["description"]}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                st.page_link(
                    feature["path"],
                    label=f'进入{feature["title"]}',
                    width="stretch",
                )


# ============================================================
# 六、页脚
# ============================================================

st.divider()

st.markdown(
    """
    <div class="home-footer">
        GameTest AI · AI 驱动的智能游戏测试平台
    </div>
    """,
    unsafe_allow_html=True,
)
