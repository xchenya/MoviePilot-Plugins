"""用模拟活动页验证领取、核验和防重复提交。"""

import importlib
import importlib.util
import logging
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import httpx


ROOT = Path(__file__).resolve().parents[3]
PLUGIN = "app.plugins.keepfrdschristmas"


def fixture_page(claimed, target="/christmas.php"):
    """构造已打开礼盒和用于模拟提交的未打开礼盒。"""
    form = ('method="get" action="/christmas.php#christmas-note"' if claimed
            else f'method="post" action="{target}"')
    status = "已打开 · +2,511 魔力 138 人点赞" if claimed else "打开礼盒"
    return f'''<div id="info_block">欢迎回来 <a href="/userdetails.php?id=123">测试用户</a></div>
    <div id="christmas"><p>2026 年 12 月 25 日</p><section id="christmas-calendar">
      <p class="christmas-progress">已打开 {int(claimed)} / 24</p>
      <ol class="christmas-doors"><li><form class="christmas-door christmas-door-today" {form}>
        <input type="hidden" name="day" value="2">
        <input type="hidden" name="csrf" value="fixture-csrf">
        <button class="christmas-door-face">02 {status}</button>
      </form></li></ol>
    </section></div>'''


class ChristmasPluginTests(unittest.TestCase):
    """在 MoviePilot 命名空间加载插件并隔离宿主和站点 I/O。"""

    def setUp(self):
        """为每个用例配置独立数据目录和模拟 HTTP 会话。"""
        directory = Path(self.enterContext(TemporaryDirectory()))

        class Base:
            def get_data_path(self):
                return directory

        host_modules = {}

        def stub(name, **attrs):
            module = ModuleType(name)
            module.__dict__.update(attrs)
            host_modules[name] = module

        for name in ("app", "app.api", "app.api.dependencies", "app.db", "app.db.oper", "app.sdk", "app.schemas"):
            stub(name, __path__=[])
        stub("app.plugins", __path__=[str(ROOT / "plugins.v3")])
        stub("app.api.dependencies.auth", get_current_active_superuser=lambda: None)
        stub("app.sdk.plugin", _PluginBase=Base)
        stub("app.sdk.config", settings=SimpleNamespace(PROXY={}))
        stub("app.sdk.logging", logger=logging.getLogger(__name__))
        stub("app.schemas.types", MessageType=SimpleNamespace(Plugin="plugin"))
        site = SimpleNamespace(cookie="session=fixture-cookie", ua="Fixture Browser")
        stub("app.db.oper.site", SiteOper=lambda: SimpleNamespace(get_by_domain=lambda domain: site))
        if importlib.util.find_spec("apscheduler") is None:
            stub("apscheduler.triggers.cron", CronTrigger=SimpleNamespace(from_crontab=lambda *args, **kwargs: None))
        self.enterContext(patch.dict(sys.modules, host_modules))
        self.module = importlib.import_module(PLUGIN)
        self.site = importlib.import_module(f"{PLUGIN}.site")
        self.now = datetime(2026, 12, 2, 10, 55, 46, tzinfo=self.module.BEIJING)
        test = self

        class Clock:
            @staticmethod
            def now(tz):
                return test.now.astimezone(tz)

        self.enterContext(patch.object(self.module, "datetime", Clock))
        self.enterContext(patch.object(self.site, "datetime", Clock))
        self.target = "/christmas.php"
        self.claimed = False
        self.timeout = False
        self.methods = []
        client = httpx.Client
        self.enterContext(patch.object(httpx, "Client", side_effect=lambda **kwargs: client(
            transport=httpx.MockTransport(self._handle_request), **kwargs,
        )))
        self.plugin = self.module.KeepFrdsChristmas()
        self.plugin.init_plugin()

    def _handle_request(self, request):
        """模拟站点领取成功或连接超时，拒绝未知请求。"""
        self.methods.append(request.method)
        self.assertEqual(request.url.host, "pt.keepfrds.com")
        self.assertEqual(request.url.path, "/christmas.php")
        self.assertEqual(request.headers["cookie"], "session=fixture-cookie")
        if request.method == "POST":
            self.assertEqual(request.content, b"day=2&csrf=fixture-csrf")
            if self.timeout:
                raise httpx.ReadTimeout("fixture timeout")
            self.claimed = True
            return httpx.Response(303, headers={"Location": "/christmas.php#christmas-note"})
        return httpx.Response(200, text=fixture_page(self.claimed, self.target))

    def test_read_and_claim_preserve_receipt_time(self):
        """刷新只读，并保留第一次成功领取的时间。"""
        self.assertTrue(self.plugin.refresh()["success"])
        self.assertEqual(self.methods, ["GET"])
        self.assertTrue(self.plugin.claim()["success"])
        self.assertEqual(self.methods, ["GET", "GET", "POST", "GET"])
        self.now += timedelta(minutes=10)
        self.assertTrue(self.plugin.refresh()["success"])
        self.assertTrue(self.plugin.claim()["success"])
        self.assertEqual(self.methods.count("POST"), 1)
        view = str(self.plugin.get_page())
        for text in ("今日礼盒已打开", "1 / 24", "+2,511 魔力", "138 人点赞", "10:55:46", "11:05:46"):
            self.assertIn(text, view)

    def test_pending_claim_survives_reload(self):
        """结果未知时，插件重新加载后仍只核验状态。"""
        self.timeout = True
        self.assertFalse(self.plugin.claim()["success"])
        self.assertIn("本轮领取结果待核验", str(self.plugin.get_page()))
        restarted = self.module.KeepFrdsChristmas()
        restarted.init_plugin()
        self.assertTrue(restarted.claim()["success"])
        self.assertEqual(self.methods.count("POST"), 1)

    def test_unrecognized_submission_target_is_read_only(self):
        """领取表单指向其他域名时，只接受本站状态读取。"""
        self.target = "https://example.invalid/christmas.php"
        self.assertTrue(self.plugin.claim()["success"])
        self.assertEqual(self.methods, ["GET"])
        self.assertIn("站点领取按钮暂未识别", str(self.plugin.get_page()))
