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
    # Shared component layer loads last so common component appearance
    # remains consistent across every page.
    "components.css",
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

# Streamlit's native theme is applied by its frontend and does not expose a
# stable global data-theme attribute. Detect the actual app-root background
# and publish a single app-wide theme attribute for our semantic CSS tokens.
st.html("""
<script>
(() => {
  if (window.__gtThemeObserverInstalled) return;
  window.__gtThemeObserverInstalled = true;

  const html = document.documentElement;
  const appSelector = '[data-testid="stApp"]';

  const syncTheme = () => {
    const appRoot = document.querySelector(appSelector);
    if (!appRoot) return;

    const background = getComputedStyle(appRoot).backgroundColor;
    const channels = background.match(/[\d.]+/g);
    if (!channels || channels.length < 3) return;

    const [r, g, b] = channels.slice(0, 3).map(Number);
    const luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
    const theme = luminance < 0.45 ? "dark" : "light";

    if (html.dataset.gtTheme !== theme) {
      html.dataset.gtTheme = theme;
    }
  };

  let scheduled = false;
  const scheduleSync = () => {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      syncTheme();
    });
  };

  syncTheme();

  // Streamlit updates its Emotion-generated app-root styles when the user
  // switches Appearance. Observe stylesheet and app-root mutations so the
  // semantic palette follows without relying on undocumented data-theme attrs.
  const headObserver = new MutationObserver(scheduleSync);
  if (document.head) {
    headObserver.observe(document.head, {
      attributes: true,
      childList: true,
      characterData: true,
      subtree: true
    });
  }

  const appRoot = document.querySelector(appSelector);
  if (appRoot) {
    const appObserver = new MutationObserver(scheduleSync);
    appObserver.observe(appRoot, { attributes: true });
  }

  window.addEventListener("pageshow", scheduleSync);
})();
</script>
""", unsafe_allow_javascript=True)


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
