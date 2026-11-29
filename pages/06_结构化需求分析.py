
import streamlit as st
import pandas as pd
import json

from components.header import render_header
from core.time_utils import format_local_datetime

from database.repositories.project_repository import list_projects
from database.repositories.document_repository import (
    list_documents,
    get_document,
)

from core.requirement_analyzer import analyze_requirement

from database.repositories.requirement_repository import (
    create_requirement_analysis,
    set_active_requirement_analysis,
)


# ============================================================
# 页面初始化
# ============================================================

render_header(
    title="结构化需求分析",
    description="通过 AI 提取业务规则、数值约束、异常场景和待确认问题，将原始需求转化为结构化数据。",
    breadcrumb=["需求中心", "结构化需求分析"],
)


# ============================================================
# 页面专属样式
# ============================================================

st.html("""
<style>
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
    font-size: 0.84rem;
    color: #85839a;
    line-height: 1.6;
}

.gt-info-panel {
    background: #ffffff;
    border: 1px solid #eeeafd;
    border-radius: 14px;
    padding: 1.1rem 1.25rem;
    margin-bottom: 1rem;
}

.gt-info-title {
    color: #39345f;
    font-size: 0.95rem;
    font-weight: 650;
    margin-bottom: 0.45rem;
}

.gt-info-desc {
    color: #85839a;
    font-size: 0.82rem;
    line-height: 1.6;
}

.gt-analysis-banner {
    background: linear-gradient(120deg, #f4f1ff 0%, #faf9ff 100%);
    border: 1px solid #e9e4ff;
    border-radius: 14px;
    padding: 1.25rem 1.4rem;
    margin: 0.8rem 0 1rem 0;
}

.gt-analysis-title {
    color: #433b83;
    font-size: 1rem;
    font-weight: 700;
    margin-bottom: 0.4rem;
}

.gt-analysis-desc {
    color: #77728f;
    font-size: 0.84rem;
    line-height: 1.7;
}

.gt-result-panel {
    background: #ffffff;
    border: 1px solid #eeeafd;
    border-radius: 14px;
    padding: 1.1rem 1.25rem;
    margin: 0.7rem 0;
}

.gt-result-heading {
    color: #39345f;
    font-size: 0.98rem;
    font-weight: 700;
    margin-bottom: 0.65rem;
}

.gt-question-panel {
    background: #fffaf1;
    border: 1px solid #f4e5c9;
    border-radius: 12px;
    padding: 1rem 1.15rem;
    margin: 0.6rem 0;
}

.gt-save-panel {
    background: #f7f6ff;
    border: 1px solid #e9e5fc;
    border-radius: 14px;
    padding: 1.2rem 1.3rem;
    margin-top: 0.8rem;
}

@media (max-width: 768px) {
    .gt-info-panel,
    .gt-result-panel,
    .gt-save-panel {
        padding: 0.9rem;
    }
}
</style>
""")


# ==================================================
# 一、Session State 初始化
# ==================================================

if "structured_analysis" not in st.session_state:
    st.session_state.structured_analysis = None

if "analysis_file_name" not in st.session_state:
    st.session_state.analysis_file_name = None

if "selected_analysis_project_id" not in st.session_state:
    st.session_state.selected_analysis_project_id = None

if "selected_analysis_document_id" not in st.session_state:
    st.session_state.selected_analysis_document_id = None

if "analysis_project_id" not in st.session_state:
    st.session_state.analysis_project_id = None

if "analysis_document_id" not in st.session_state:
    st.session_state.analysis_document_id = None

if "saved_analysis_id" not in st.session_state:
    st.session_state.saved_analysis_id = None

if "saved_analysis_created_at" not in st.session_state:
    st.session_state.saved_analysis_created_at = None


# ==================================================
# 二、辅助函数
# ==================================================

def get_project_name(project):
    return (
        project.get("name")
        or project.get("project_name")
        or project.get("title")
        or project.get("id", "未命名项目")
    )


def get_document_name(document):
    return (
        document.get("file_name")
        or document.get("original_filename")
        or document.get("document_name")
        or document.get("filename")
        or document.get("document_key")
        or document.get("id", "未命名文档")
    )


def get_document_type(document):
    return (
        document.get("file_type")
        or document.get("document_type")
        or "未知"
    )


def get_document_content(document):
    return document.get("parsed_content") or ""


def get_document_label(document):
    name = get_document_name(document)
    version = document.get("version", "?")
    document_key = document.get("document_key", "")

    return f"{name} | {document_key} | V{version}"


# ==================================================
# 三、选择项目
# ==================================================

st.markdown("""
<div class="gt-section">
    <div class="gt-section-title">一、选择项目</div>
    <div class="gt-section-desc">
        选择需要进行需求分析的游戏项目。
    </div>
</div>
""", unsafe_allow_html=True)

try:
    projects = list_projects()
except Exception as e:
    st.error("读取项目列表失败")
    st.exception(e)
    st.stop()

if not projects:
    st.info("当前没有可用项目，请先创建项目。")
    st.stop()

project_map = {
    project["id"]: project
    for project in projects
}

project_ids = list(project_map.keys())

with st.container(border=True):
    selected_project_id = st.selectbox(
        "选择项目",
        options=project_ids,
        format_func=lambda project_id: get_project_name(
            project_map[project_id]
        ),
        key="analysis_project_selector",
    )


# ==================================================
# 四、选择最新有效文档版本
# ==================================================

st.markdown("""
<div class="gt-section">
    <div class="gt-section-title">二、选择需求文档</div>
    <div class="gt-section-desc">
        自动读取每个文档标识下版本号最新且未删除的需求版本。
    </div>
</div>
""", unsafe_allow_html=True)

try:
    all_documents = list_documents(
        project_id=selected_project_id
    )

    documents = [doc for doc in all_documents if doc.get("is_active") and not doc.get("is_deleted")]

except Exception as e:
    st.error("读取项目文档列表失败")
    st.exception(e)
    st.stop()

if not documents:
    st.info(
        "当前项目没有可用的需求文档版本，请先上传需求文档或恢复已删除版本。"
    )
    st.stop()

document_map = {
    document["id"]: document
    for document in documents
}

document_ids = list(document_map.keys())

with st.container(border=True):
    selected_document_id = st.selectbox(
        "选择需求文档",
        options=document_ids,
        format_func=lambda document_id: get_document_label(
            document_map[document_id]
        ),
        key="analysis_document_selector",
    )


# ==================================================
# 五、切换项目或文档时清除旧分析结果
# ==================================================

if (
    st.session_state.selected_analysis_project_id != selected_project_id
    or
    st.session_state.selected_analysis_document_id != selected_document_id
):
    st.session_state.structured_analysis = None
    st.session_state.analysis_file_name = None

    st.session_state.analysis_project_id = None
    st.session_state.analysis_document_id = None

    st.session_state.saved_analysis_id = None
    st.session_state.saved_analysis_created_at = None

    st.session_state.selected_analysis_project_id = selected_project_id
    st.session_state.selected_analysis_document_id = selected_document_id


# ==================================================
# 六、读取选中文档完整内容
# ==================================================

st.markdown("""
<div class="gt-section">
    <div class="gt-section-title">三、文档信息</div>
    <div class="gt-section-desc">
        查看当前选中文档的基本信息和导入内容。
    </div>
</div>
""", unsafe_allow_html=True)

try:
    selected_document = get_document(selected_document_id)
except Exception as e:
    st.error("读取文档详情失败")
    st.exception(e)
    st.stop()

if selected_document is None:
    st.error("找不到选中的文档记录。")
    st.stop()

if selected_document.get("is_deleted", 0):
    st.warning("该文档已被删除，不能用于新的需求分析。")
    st.stop()

if selected_document.get("project_id") != selected_project_id:
    st.error("文档所属项目与当前选择的项目不一致。")
    st.stop()

content = get_document_content(selected_document)

if not content.strip():
    st.warning("该文档没有可用于分析的解析文本。")
    st.stop()


# ==================================================
# 七、展示文档元信息
# ==================================================

with st.container(border=True):

    st.markdown("**当前分析文档**")

    st.write(f"**文档名称：** {get_document_name(selected_document)}")

    st.write(
        f"**导入时间：** "
        f"{format_local_datetime(selected_document.get('created_at'))}"
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "文档版本",
        f"V{selected_document.get('version', '-')}"
    )

    col2.metric(
        "文档类型",
        get_document_type(selected_document)
    )

    col3.metric(
        "文本字符数",
        f"{len(content):,}"
    )

    col4.metric(
        "文档标识",
        selected_document.get("document_key", "-")
    )


# ==================================================
# 八、查看文档解析内容
# ==================================================

st.markdown("""
<div class="gt-section">
    <div class="gt-section-title">四、文档解析内容</div>
    <div class="gt-section-desc">
        可展开查看完整原始文本，确认需求上下文。
    </div>
</div>
""", unsafe_allow_html=True)

with st.expander("查看完整文档文本", expanded=False):
    st.text_area(
        "原始文档文本",
        value=content,
        height=350,
        disabled=True,
    )


# ==================================================
# 九、执行结构化需求分析
# ==================================================

st.markdown("""
<div class="gt-section">
    <div class="gt-section-title">五、结构化需求分析</div>
</div>
""", unsafe_allow_html=True)

st.html("""
<div class="gt-analysis-banner">
    <div class="gt-analysis-title">AI 需求分析</div>
    <div class="gt-analysis-desc">
        AI 将从当前文档中提取业务规则、前置条件、业务状态、
        数值约束、异常场景以及待策划确认的问题。
        分析结果经过 Pydantic 数据结构校验后展示。
    </div>
</div>
""")

if st.button(
    "开始结构化需求分析",
    type="primary",
    width="stretch",
):

    st.session_state.saved_analysis_id = None
    st.session_state.saved_analysis_created_at = None

    with st.spinner("AI 正在分析策划需求，请稍候..."):

        try:
            result = analyze_requirement(content)

            analysis_data = result.model_dump(
                mode="json"
            )

            st.session_state.structured_analysis = analysis_data

            st.session_state.analysis_project_id = selected_project_id
            st.session_state.analysis_document_id = selected_document_id

            st.session_state.analysis_file_name = get_document_name(
                selected_document
            )

            st.success("结构化需求分析完成！")

        except Exception as e:
            st.session_state.structured_analysis = None
            st.session_state.analysis_project_id = None
            st.session_state.analysis_document_id = None

            st.error("需求分析失败，请检查 AI 服务或返回数据。")
            st.exception(e)


# ==================================================
# 十、展示分析结果
# ==================================================

result = st.session_state.structured_analysis

is_current_analysis = (
    result is not None
    and st.session_state.analysis_project_id == selected_project_id
    and st.session_state.analysis_document_id == selected_document_id
)

if is_current_analysis:

    st.divider()

    st.markdown("""
    <div class="gt-section">
        <div class="gt-section-title">六、分析结果</div>
        <div class="gt-section-desc">
            以下内容为 AI 从当前需求文档中提取的结构化信息。
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.caption(
        f"分析文档：{st.session_state.analysis_file_name}"
    )

    # ==================================================
    # 1. 需求摘要
    # ==================================================

    with st.container(border=True):

        st.markdown("**一、需求摘要**")

        st.markdown(f"**功能模块：** {result['module']}")

        st.write(result["summary"])


    # ==================================================
    # 2. 核心业务规则
    # ==================================================

    with st.container(border=True):

        st.markdown("**二、核心业务规则**")

        rules = result.get("business_rules", [])

        if rules:
            rule_rows = []

            for rule in rules:
                rule_rows.append({
                    "规则编号": rule["rule_id"],
                    "规则描述": rule["rule_text"],
                    "需求依据": rule["source_text"],
                    "确认状态": (
                        "已明确"
                        if rule["status"] == "confirmed"
                        else "待确认"
                    ),
                })

            st.dataframe(
                pd.DataFrame(rule_rows),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("暂未提取到业务规则。")


    # ==================================================
    # 3. 前置条件
    # ==================================================

    with st.container(border=True):

        st.markdown("**三、前置条件**")

        preconditions = result.get("preconditions", [])

        if preconditions:
            for item in preconditions:
                st.markdown(f"- {item}")
        else:
            st.info("暂未提取到前置条件。")


    # ==================================================
    # 4. 业务状态
    # ==================================================

    with st.container(border=True):

        st.markdown("**四、业务状态**")

        states = result.get("states", [])

        if states:
            for item in states:
                st.markdown(f"- {item}")
        else:
            st.info("暂未提取到业务状态。")


    # ==================================================
    # 5. 数值约束
    # ==================================================

    with st.container(border=True):

        st.markdown("**五、数值约束**")

        numeric_constraints = result.get(
            "numeric_constraints", []
        )

        if numeric_constraints:
            numeric_rows = []

            for item in numeric_constraints:
                value = item.get("value")

                numeric_rows.append({
                    "数值名称": str(item.get("name") or ""),
                    # 展示层统一转换为字符串，避免 int / float / str 混合
                    "数值": "" if value is None else str(value),
                    "单位": str(item.get("unit") or ""),
                    "说明": str(item.get("description") or ""),
                })

            numeric_df = pd.DataFrame(
                numeric_rows,
                columns=["数值名称", "数值", "单位", "说明"],
            )

            st.dataframe(
                numeric_df,
                width="stretch",
                hide_index=True,
            )

        else:
            st.info("暂未提取到数值约束。")


    # ==================================================
    # 6. 异常场景
    # ==================================================

    with st.container(border=True):

        st.markdown("**六、异常场景**")

        exception_cases = result.get(
            "exception_cases", []
        )

        if exception_cases:
            for item in exception_cases:
                st.markdown(f"- {item}")
        else:
            st.info("暂未提取到异常场景。")


    # ==================================================
    # 7. 待策划确认的问题
    # ==================================================

    with st.container(border=True):

        st.markdown("**七、待策划确认的问题**")

        questions = result.get("open_questions", [])

        if questions:
            for index, question in enumerate(questions, 1):
                st.warning(f"{index}. {question}")
        else:
            st.success("当前未发现需要确认的问题。")


    # ==================================================
    # 8. JSON 结构化数据
    # ==================================================

    st.markdown("""
    <div class="gt-section">
        <div class="gt-section-title">八、结构化数据</div>
        <div class="gt-section-desc">
            可查看完整 JSON 或下载分析结果。
        </div>
    </div>
    """, unsafe_allow_html=True)

    with st.expander("查看完整 JSON"):
        st.json(result)

    json_text = json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
    )

    st.download_button(
        label="下载需求分析 JSON",
        data=json_text,
        file_name="requirement_analysis.json",
        mime="application/json",
    )


    # ==================================================
    # 十一、数据库持久化
    # ==================================================

    st.divider()

    st.markdown("""
    <div class="gt-section">
        <div class="gt-section-title">九、保存分析结果</div>
        <div class="gt-section-desc">
            将当前结构化分析结果保存为项目分析记录。
        </div>
    </div>
    """, unsafe_allow_html=True)

    if st.session_state.saved_analysis_id:

        st.success("当前分析结果已经保存到数据库。")

        with st.container(border=True):

            st.write(
                f"**分析记录 ID：** "
                f"`{st.session_state.saved_analysis_id}`"
            )

            st.write(
                f"**创建时间：** "
                f"{format_local_datetime(st.session_state.saved_analysis_created_at)}"
            )
            if st.button("将此分析记录设为有效", key=f"activate_saved_analysis_{st.session_state.saved_analysis_id}"):
                try:
                    set_active_requirement_analysis(st.session_state.saved_analysis_id)
                    st.success("已设为该需求版本的有效分析记录；原有效记录已废弃。")
                except Exception as e:
                    st.error(f"设定有效分析记录失败：{e}")

    else:

        with st.container(border=True):

            st.info(
                "当前分析结果尚未保存。确认分析内容无误后，可以保存到数据库。"
            )

            if st.button(
                "保存分析结果",
                type="primary",
                width="stretch",
                key="save_requirement_analysis",
            ):

                try:
                    with st.spinner("正在保存分析结果..."):

                        saved_record = create_requirement_analysis(
                            project_id=selected_project_id,
                            document_id=selected_document_id,
                            module=result["module"],
                            summary=result["summary"],
                            analysis_data=result,
                        )

                    st.session_state.saved_analysis_id = saved_record["id"]
                    st.session_state.saved_analysis_created_at = saved_record["created_at"]

                    st.success("分析结果已成功保存到数据库！")

                    st.write(
                        f"**分析记录 ID：** `{saved_record['id']}`"
                    )

                    st.write(
                        f"**创建时间：** "
                        f"{format_local_datetime(saved_record.get('created_at'))}"
                    )

                except Exception as e:
                    st.error("分析结果保存失败，请检查数据库记录和关联关系。")
                    st.exception(e)

else:
    st.info(
        "当前文档尚未生成结构化分析结果，请点击上方按钮开始分析。"
    )


st.divider()
st.caption("GameTest AI · 结构化需求分析")
