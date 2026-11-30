import streamlit as st
from pathlib import Path

from components.navigation import get_pages
from components.sidebar import render_sidebar


# ============================================================
# 一、基础页面配置
# ============================================================

st.set_page_config(
    page_title="GameTest AI",
    page_icon="🎮",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ============================================================
# 二、加载全局 CSS
# ============================================================

BASE_DIR = Path(__file__).parent
STYLE_DIR = BASE_DIR / "styles"

# main.css 保留尚未迁移的全局布局、按钮及项目卡片样式。
# 主题变量、原生控件、共享组件和页面样式由后续样式文件统一管理。
CSS_FILES = [
    "main.css",
    "tokens.css",
    "themes.css",
    "reset.css",
    "typography.css",
    "layout.css",
    "components.css",
    "navigation.css",
    "pages/home.css",
    "pages/projects.css",
    "pages/requirements.css",
    "pages/test-points.css",
    "pages/test-cases.css",
    "pages/project-detail.css",
    "pages/requirement-detail.css",
    "pages/test-point-detail.css",
    "pages/test-case-detail.css",
]

css_parts = []
for css_file in CSS_FILES:
    css_path = STYLE_DIR / css_file
    if css_path.exists():
        css_parts.append(css_path.read_text(encoding="utf-8"))

if css_parts:
    st.markdown(
        "<style>\n" + "\n".join(css_parts) + "\n</style>",
        unsafe_allow_html=True,
    )


# ============================================================
# 三、注册页面路由
# ============================================================

pages = get_pages()


# ============================================================
# 四、启动 Streamlit 路由
# ============================================================

current_page = st.navigation(
    pages,
    position="hidden",
)


# ============================================================
# 五、渲染统一侧边栏
# ============================================================

render_sidebar(pages)


# ============================================================
# 六、执行当前页面
# ============================================================

current_page.run()
