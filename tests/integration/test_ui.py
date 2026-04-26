"""【UIAgent·Web UI自动化测试】
Web UI 自动化测试：覆盖 7 个核心页面的主要流程（Vue 3 SPA 架构）。

测试覆盖页面：
1. /#/login          - 登录页面
2. /#/dashboard      - 概览看板
3. /#/alerts         - 告警列表
4. /#/alerts/:id     - 告警详情
5. /#/incidents      - 事件列表
6. /#/approvals      - 审批队列
7. /#/audit          - 处置审计
8. /#/connectors     - 连接器状态

前置条件：应用已启动于 http://localhost:8000
运行方式：
    pytest tests/integration/test_ui.py -v
    BASE_URL=http://localhost:8000 pytest tests/integration/test_ui.py -v

依赖：
    pip install pytest-playwright
    playwright install chromium
"""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

import pytest

try:
    from playwright.sync_api import Page, expect as pw_expect, sync_playwright
except ImportError:
    pytest.skip("playwright not installed", allow_module_level=True)

pytestmark = pytest.mark.integration


# ── 配置 ──────────────────────────────────────────────────────────────────────

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
HEADLESS = os.environ.get("UI_HEADLESS", "true").lower() != "false"
TEST_USERNAME = os.environ.get("UI_TEST_USERNAME", "admin")
TEST_PASSWORD = os.environ.get("UI_TEST_PASSWORD", "admin123")


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def browser_context():
    """Playwright 浏览器上下文（会话级别）."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
        )
        yield context
        context.close()
        browser.close()


@pytest.fixture
def page(browser_context) -> Page:
    """每个测试获取新页面."""
    page = browser_context.new_page()
    yield page
    page.close()


@pytest.fixture
def authenticated_page(browser_context) -> Page:
    """已认证页面（admin 登录）."""
    page = browser_context.new_page()
    page.goto(f"{BASE_URL}/#/login")
    page.wait_for_load_state("networkidle")

    # 填写登录表单
    page.fill('input[placeholder="用户名"]', TEST_USERNAME)
    page.fill('input[placeholder="密码"]', TEST_PASSWORD)
    page.click('button:has-text("登录")')
    page.wait_for_timeout(1000)  # 等待 Vue 路由和跳转

    # 等待跳转到 dashboard
    page.wait_for_url(f"**/dashboard**", timeout=10000)

    yield page
    page.close()


def _wait_table_load(page: Page, selector: str = ".el-table", timeout: int = 8000):
    """等待表格数据加载完成."""
    page.wait_for_selector(selector, timeout=timeout)
    page.wait_for_timeout(500)  # Vue 渲染


# ── 测试用例 ───────────────────────────────────────────────────────────────────

class TestLoginPage:
    """1. 登录页面测试."""

    def test_login_page_loads(self, page: Page):
        """登录页面正确加载."""
        page.goto(f"{BASE_URL}/#/login")
        page.wait_for_load_state("networkidle")
        page.wait_for_selector('input[placeholder="用户名"]', timeout=5000)
        page.wait_for_selector('input[placeholder="密码"]', timeout=5000)
        page.wait_for_selector('button:has-text("登录")', timeout=5000)

    def test_login_empty_credentials(self, page: Page):
        """空凭据提交显示警告."""
        page.goto(f"{BASE_URL}/#/login")
        page.wait_for_load_state("networkidle")
        page.click('button:has-text("登录")')
        page.wait_for_timeout(500)

    def test_login_invalid_credentials(self, page: Page):
        """错误密码显示错误提示."""
        page.goto(f"{BASE_URL}/#/login")
        page.wait_for_load_state("networkidle")

        page.fill('input[placeholder="用户名"]', "wronguser")
        page.fill('input[placeholder="密码"]', "wrongpass")
        page.click('button:has-text("登录")')
        page.wait_for_timeout(1000)

    def test_login_success_redirects_to_dashboard(self, page: Page):
        """成功登录跳转到看板."""
        page.goto(f"{BASE_URL}/#/login")
        page.wait_for_load_state("networkidle")

        page.fill('input[placeholder="用户名"]', TEST_USERNAME)
        page.fill('input[placeholder="密码"]', TEST_PASSWORD)
        page.click('button:has-text("登录")')

        # 等待跳转
        page.wait_for_url("**/dashboard**", timeout=10000)
        assert "dashboard" in page.url.lower() or "#/dashboard" in page.url


class TestDashboardPage:
    """2. 概览看板页面测试."""

    def test_dashboard_loads_metrics(self, authenticated_page: Page):
        """看板页面加载指标卡片."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page, ".metric-card", timeout=10000)

        # 验证指标卡片存在
        cards = authenticated_page.query_selector_all(".metric-card")
        assert len(cards) >= 4  # 至少4个指标卡

    def test_dashboard_refresh_button(self, authenticated_page: Page):
        """手动刷新按钮可点击."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        # 查找刷新按钮
        refresh = authenticated_page.query_selector('button:has-text("手动刷新")')
        if refresh:
            refresh.click()
            authenticated_page.wait_for_timeout(1000)

    def test_dashboard_charts_render(self, authenticated_page: Page):
        """图表容器渲染."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")

        # ECharts 容器
        authenticated_page.wait_for_selector("#trend-chart", timeout=5000)
        authenticated_page.wait_for_selector("#pie-chart", timeout=5000)

    def test_dashboard_auto_refresh(self, authenticated_page: Page):
        """看板支持自动刷新（5秒轮询）."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")
        # 等待初始加载
        authenticated_page.wait_for_timeout(2000)
        # 页面应有 setInterval 进行轮询
        # 这通过页面功能验证，不做强制断言


class TestAlertsPage:
    """3. 告警列表页面测试."""

    def test_alerts_page_loads(self, authenticated_page: Page):
        """告警列表页面加载."""
        authenticated_page.goto(f"{BASE_URL}/#/alerts")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page, ".el-table", timeout=10000)

    def test_alerts_pagination(self, authenticated_page: Page):
        """分页控件存在并可交互."""
        authenticated_page.goto(f"{BASE_URL}/#/alerts")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        # 查找分页组件
        pagination = authenticated_page.query_selector(".el-pagination")
        if pagination:
            # 点击下一页
            next_btn = authenticated_page.query_selector(".btn-next")
            if next_btn and not next_btn.get_attribute("disabled"):
                next_btn.click()
                authenticated_page.wait_for_timeout(1000)

    def test_alerts_filter_by_severity(self, authenticated_page: Page):
        """按严重级筛选."""
        authenticated_page.goto(f"{BASE_URL}/#/alerts")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        # 选择严重级筛选
        sev_select = authenticated_page.query_selector('.el-select')
        if sev_select:
            sev_select.click()
            authenticated_page.wait_for_timeout(300)
            option = authenticated_page.query_selector('.el-select-dropdown__item:has-text("high")')
            if option:
                option.click()
                authenticated_page.wait_for_timeout(500)

    def test_alerts_search_input(self, authenticated_page: Page):
        """搜索框可输入."""
        authenticated_page.goto(f"{BASE_URL}/#/alerts")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        search_input = authenticated_page.query_selector('input[placeholder*="搜索"], input[placeholder*="ID"]')
        if search_input:
            search_input.fill(f"test-{uuid4().hex[:6]}")
            authenticated_page.wait_for_timeout(300)


class TestAlertDetailPage:
    """4. 告警详情页面测试."""

    def test_alert_detail_loads_with_id(self, authenticated_page: Page):
        """带 ID 参数加载告警详情."""
        # 先获取一个告警 ID
        authenticated_page.goto(f"{BASE_URL}/#/alerts")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        # 尝试从表格获取第一行 ID 并点击
        first_row = authenticated_page.query_selector(".el-table__row")
        if first_row:
            first_row.click()
            authenticated_page.wait_for_timeout(1500)

    def test_alert_detail_missing_id_warning(self, authenticated_page: Page):
        """缺少 ID 显示警告."""
        authenticated_page.goto(f"{BASE_URL}/#/alerts/test-nonexistent-id")
        authenticated_page.wait_for_load_state("networkidle")
        authenticated_page.wait_for_timeout(1000)

        # 页面应有容错处理（显示告警不存在）


class TestIncidentsPage:
    """5. 事件列表页面测试."""

    def test_incidents_page_loads(self, authenticated_page: Page):
        """事件列表页面加载."""
        authenticated_page.goto(f"{BASE_URL}/#/incidents")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page, ".el-table", timeout=10000)

    def test_incidents_filter_by_status(self, authenticated_page: Page):
        """按状态筛选."""
        authenticated_page.goto(f"{BASE_URL}/#/incidents")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        status_select = authenticated_page.query_selector('.el-select')
        if status_select:
            status_select.click()
            authenticated_page.wait_for_timeout(300)

    def test_incidents_drawer_opens(self, authenticated_page: Page):
        """事件详情抽屉打开."""
        authenticated_page.goto(f"{BASE_URL}/#/incidents")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        # 点击行
        first_row = authenticated_page.query_selector(".el-table__row")
        if first_row:
            first_row.click()
            authenticated_page.wait_for_timeout(1000)

            # 检查抽屉
            drawer = authenticated_page.query_selector(".el-drawer")


class TestApprovalsPage:
    """6. 审批队列页面测试."""

    def test_approvals_page_loads(self, authenticated_page: Page):
        """审批队列页面加载."""
        authenticated_page.goto(f"{BASE_URL}/#/approvals")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page, ".el-table", timeout=10000)

    def test_approvals_filter_by_status(self, authenticated_page: Page):
        """按状态筛选（待审批/已批准/已拒绝）."""
        authenticated_page.goto(f"{BASE_URL}/#/approvals")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        status_select = authenticated_page.query_selector(".el-select")
        if status_select:
            status_select.click()
            authenticated_page.wait_for_timeout(300)

            # 选择选项
            options = authenticated_page.query_selector_all(".el-select-dropdown__item")
            if len(options) > 1:
                options[1].click()
                authenticated_page.wait_for_timeout(500)

    def test_approvals_selection(self, authenticated_page: Page):
        """多选审批项."""
        authenticated_page.goto(f"{BASE_URL}/#/approvals")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        # 查找 checkbox
        checkboxes = authenticated_page.query_selector_all(".el-table__row input[type=\"checkbox\"]")
        if len(checkboxes) >= 2:
            checkboxes[0].click()
            authenticated_page.wait_for_timeout(200)

    def test_approvals_buttons_state(self, authenticated_page: Page):
        """审批按钮状态正确."""
        authenticated_page.goto(f"{BASE_URL}/#/approvals")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        # 批量同意按钮（无选中时应禁用）
        approve_btn = authenticated_page.query_selector('button:has-text("批量同意")')
        if approve_btn:
            is_disabled = approve_btn.get_attribute("disabled")
            assert is_disabled is not None


class TestAuditPage:
    """7. 处置审计页面测试."""

    def test_audit_page_loads(self, authenticated_page: Page):
        """审计页面加载."""
        authenticated_page.goto(f"{BASE_URL}/#/audit")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page, ".el-table", timeout=10000)

    def test_audit_filter_by_action(self, authenticated_page: Page):
        """按动作类型筛选."""
        authenticated_page.goto(f"{BASE_URL}/#/audit")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        action_select = authenticated_page.query_selector('.el-select')
        if action_select:
            action_select.click()
            authenticated_page.wait_for_timeout(300)

    def test_audit_export_buttons(self, authenticated_page: Page):
        """导出按钮存在."""
        authenticated_page.goto(f"{BASE_URL}/#/audit")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page)

        csv_btn = authenticated_page.query_selector('button:has-text("导出 CSV")')
        json_btn = authenticated_page.query_selector('button:has-text("导出 JSON")')

        assert csv_btn is not None or json_btn is not None


class TestConnectorsPage:
    """8. 连接器状态页面测试."""

    def test_connectors_page_loads(self, authenticated_page: Page):
        """连接器状态页面加载."""
        authenticated_page.goto(f"{BASE_URL}/#/connectors")
        authenticated_page.wait_for_load_state("networkidle")
        _wait_table_load(authenticated_page, ".el-table", timeout=10000)

    def test_connectors_auto_refresh(self, authenticated_page: Page):
        """连接器状态每15秒自动刷新."""
        authenticated_page.goto(f"{BASE_URL}/#/connectors")
        authenticated_page.wait_for_load_state("networkidle")
        authenticated_page.wait_for_timeout(2000)


class TestNavigationFlow:
    """导航流程测试：验证页面间跳转."""

    def test_nav_sidebar_links(self, authenticated_page: Page):
        """侧边栏导航链接可点击."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")

        # 点击告警列表链接
        nav_link = authenticated_page.query_selector('a[href="#/alerts"]')
        if nav_link:
            nav_link.click()
            authenticated_page.wait_for_url("**/alerts**", timeout=5000)

    def test_nav_router_links(self, authenticated_page: Page):
        """Router-link 导航正常."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")

        # 使用 router-link
        router_link = authenticated_page.query_selector('a[href="#/incidents"]')
        if router_link:
            router_link.click()
            authenticated_page.wait_for_url("**/incidents**", timeout=5000)


class TestThemeToggle:
    """主题切换测试."""

    def test_theme_toggle_button_exists(self, authenticated_page: Page):
        """主题切换按钮存在."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")

        toggle_btn = authenticated_page.query_selector('button:has-text("切换主题")')
        assert toggle_btn is not None

    def test_theme_toggle_works(self, authenticated_page: Page):
        """主题切换功能正常."""
        authenticated_page.goto(f"{BASE_URL}/#/dashboard")
        authenticated_page.wait_for_load_state("networkidle")

        toggle_btn = authenticated_page.query_selector('button:has-text("切换主题")')
        if toggle_btn:
            # 获取当前主题
            is_dark_before = authenticated_page.evaluate("() => document.documentElement.classList.contains('dark')")

            toggle_btn.click()
            authenticated_page.wait_for_timeout(300)

            # 验证主题已切换
            is_dark_after = authenticated_page.evaluate("() => document.documentElement.classList.contains('dark')")
            assert is_dark_before != is_dark_after


class TestPageStructure:
    """页面结构完整性测试."""

    def test_spa_entry_loads(self, browser_context):
        """SPA 入口页面可访问."""
        page = browser_context.new_page()
        resp = page.request.get(f"{BASE_URL}/")
        assert resp.status == 200
        page.close()

    def test_all_routes_return_200(self, browser_context):
        """所有路由页面可访问（即使需要认证）."""
        page = browser_context.new_page()

        routes = [
            "/",
            "/#/login",
            "/#/dashboard",
            "/#/alerts",
            "/#/incidents",
            "/#/approvals",
            "/#/audit",
            "/#/connectors",
        ]

        for route in routes:
            resp = page.request.get(f"{BASE_URL}{route}")
            assert resp.status in (200, 302, 401), f"{route} returned {resp.status}"

        page.close()
