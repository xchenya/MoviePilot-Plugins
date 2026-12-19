"""用模拟活动页验证领取、核验和防重复提交。"""

import importlib
import importlib.util
import logging
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from typing import Generic, TypeVar
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel


ROOT = Path(__file__).resolve().parents[3]
PLUGIN = "app.plugins.keepfrdschristmas"
Data = TypeVar("Data")


class Response(BaseModel, Generic[Data]):
    """与宿主三字段协议一致的离线响应。"""

    success: bool
    message: str = ""
    data: Data | None = None


def fixture_page(claimed, target="/christmas.php", show_note=False, *, liked=False, like_target="/christmas.php"):
    """构造已打开礼盒和用于模拟提交的未打开礼盒。"""
    form = ('method="get" action="/christmas.php#christmas-note"' if claimed
            else f'method="post" action="{target}"')
    status = "已打开 · +2,511 魔力" if claimed else "今日可打开"
    submit = '' if claimed else ' name="action" value="open" aria-current="date"'
    fields = '' if claimed else '''<input type="hidden" name="csrf_token" value="fixture-csrf">
        <input type="hidden" name="season_year" value="2026">'''
    first = '<li><div class="christmas-door christmas-door-expired"><div class="christmas-door-face">01 已过期</div></div></li>'
    locked = ''.join(
        '<li><div class="christmas-door christmas-door-locked">'
        f'<div class="christmas-door-face">{day:02d} 待解锁</div></div></li>'
        for day in range(3, 25)
    )
    note = f'''<dialog id="christmas-note"><h2 id="christmas-note-title">12 月 2 日礼盒</h2>
      <p class="christmas-reward">已领取 <strong>2,511</strong> 魔力</p>
      <p class="christmas-reward-formula">基础 100 + 示例奖励</p>
      <p class="christmas-prompt">示例提示词</p>
      <form method="post" action="{like_target}">
        <input type="hidden" name="csrf_token" value="fixture-like-token">
        <input type="hidden" name="season_year" value="2026">
        <input type="hidden" name="day" value="2">
        <button type="submit" name="action" value="{'unlike' if liked else 'like'}"
            aria-pressed="{str(liked).lower()}">点赞 · {141 if liked else 140} 人</button>
      </form></dialog>''' if show_note else ''
    return f'''<div id="info_block">欢迎回来 <a href="/userdetails.php?id=123">测试用户</a></div>
    <div id="christmas"><p>2026 年 12 月 25 日</p><section id="christmas-calendar">
      <p class="christmas-progress">已打开 {int(claimed)} / 24</p>{note}
      <ol class="christmas-doors">{first}<li><form class="christmas-door christmas-door-today" {form}>
        <input type="hidden" name="day" value="2">{fields}
        <button type="submit" class="christmas-door-face" id="christmas-door-2"{submit}>
          <time datetime="2026-12-02">02</time><span>{status}</span>
          <span class="christmas-door-likes">138 人点赞</span>
        </button>
      </form></li>{locked}</ol>
    </section></div>'''


def view_nodes(tree):
    """遍历当前详情页的 Vuetify 节点。"""
    for node in tree:
        yield node
        yield from view_nodes(node.get("content", []))


def total_reward_text(page):
    tile = next(node for node in view_nodes(page)
                if "frds-metric--total" in node.get("props", {}).get("class", "").split())
    return [
        node["text"] for node in view_nodes([tile])
        if "text" in node and node.get("props", {}).get("aria-hidden") != "true"
    ]


class ChristmasPluginTests(unittest.TestCase):
    """在 MoviePilot 命名空间加载插件并隔离宿主和站点 I/O。"""

    def setUp(self):
        """为每个用例配置独立数据目录和模拟 HTTP 会话。"""
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.logfile = directory / "logs/plugins/keepfrdschristmas.log"

        class Base:
            def get_data_path(self):
                return directory

            def update_config(self, config):
                self.saved_config = dict(config)
                return True

        def admin(authorization: str = Header(default="")):
            if authorization != "Bearer fixture-admin":
                raise HTTPException(status_code=403)

        host_modules = {}

        def stub(name, **attrs):
            module = ModuleType(name)
            module.__dict__.update(attrs)
            host_modules[name] = module

        for name in ("app", "app.api", "app.api.dependencies", "app.db", "app.db.oper", "app.sdk", "app.schemas"):
            stub(name, __path__=[])
        stub("app.plugins", __path__=[str(ROOT / "plugins.v3")])
        stub("app.api.dependencies.auth", get_current_active_superuser=admin)
        stub("app.sdk.plugin", _PluginBase=Base)
        stub("app.sdk.config", settings=SimpleNamespace(PROXY={}, LOG_PATH=directory / "logs"))
        stub("app.sdk.logging", logger=logging.getLogger(__name__))
        stub("app.schemas.response", Response=Response)
        stub("app.schemas.types", MessageType=SimpleNamespace(Plugin="plugin"))
        site = SimpleNamespace(cookie="session=fixture-cookie", ua="Fixture Browser")
        stub("app.db.oper.site", SiteOper=lambda: SimpleNamespace(get_by_domain=lambda domain: site))
        if importlib.util.find_spec("apscheduler") is None:
            stub("apscheduler.triggers.cron", CronTrigger=SimpleNamespace(from_crontab=lambda *args, **kwargs: None))
            stub("apscheduler.triggers.date", DateTrigger=SimpleNamespace)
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
        self.liked = False
        self.like_target = "/christmas.php"
        self.like_unconfirmed = False
        self.like_actions = []
        self.methods = []
        self.note_requests = []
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
            fields = parse_qs(request.content.decode("ascii"))
            action = fields["action"][0]
            if action in ("like", "unlike"):
                self.assertTrue(self.claimed)
                self.assertEqual(fields, {
                    "action": [action], "csrf_token": ["fixture-like-token"], "season_year": ["2026"], "day": ["2"],
                })
                self.assertEqual(request.headers["referer"], "https://pt.keepfrds.com/christmas.php?day=2")
                self.like_actions.append(action)
                if not self.like_unconfirmed:
                    self.liked = action == "like"
                return httpx.Response(303, headers={"Location": "/christmas.php?day=2#christmas-note"})
            self.assertEqual(request.content, b"day=2&csrf_token=fixture-csrf&season_year=2026&action=open")
            if self.timeout:
                raise httpx.ReadTimeout("fixture timeout")
            self.claimed = True
            return httpx.Response(303, headers={"Location": "/christmas.php#christmas-note"})
        day = request.url.params.get("day")
        if day is not None:
            self.note_requests.append(day)
            self.assertTrue(self.claimed)
            self.assertEqual(day, "2")
        return httpx.Response(200, text=fixture_page(
            self.claimed, self.target, show_note=day is not None, liked=self.liked, like_target=self.like_target,
        ))

    def test_read_and_claim_preserve_receipt_time(self):
        """刷新只读，并保留第一次成功领取的时间。"""
        self.assertEqual(total_reward_text(self.plugin.get_page()), ["累计获得魔力", "—", "刷新后统计"])
        self.assertTrue(self.plugin.refresh().success)
        self.assertEqual(self.methods, ["GET"])
        self.assertEqual(total_reward_text(self.plugin.get_page()), ["累计获得魔力", "0", "魔力", "本期已统计 0 天"])
        tiles = {
            node["props"]["data-gift-day"]: node
            for node in view_nodes(self.plugin.get_page())
            if "data-gift-day" in node.get("props", {})
        }
        self.assertEqual(tiles[2]["events"]["click"]["api"], "plugin/KeepFrdsChristmas/claim")
        self.assertNotIn("events", tiles[3])
        self.assertTrue(self.plugin.claim().success)
        self.assertEqual(self.methods, ["GET", "GET", "POST", "GET"])
        self.now += timedelta(minutes=10)
        self.assertTrue(self.plugin.refresh().success)
        self.assertTrue(self.plugin.claim().success)
        self.assertEqual(self.methods.count("POST"), 1)
        self.assertEqual(total_reward_text(self.plugin.get_page()), ["累计获得魔力", "2,511", "魔力", "本期已统计 1 天"])
        view = str(self.plugin.get_page())
        for text in ("今日礼盒已打开", "1 / 24", "+2,511 魔力", "138 人点赞", "10:55:46", "11:05:46"):
            self.assertIn(text, view)
        self.assertNotIn("今日礼盒领取成功", view)

    def test_total_reward_sums_saved_gifts_by_date_for_the_current_season(self):
        """站点同步的历史奖励直接计入，同额的不同日期分别计入。"""
        self.now = datetime(2026, 12, 8, 12, 0, tzinfo=self.module.BEIJING)
        history = {
            f"2026-12-{day:02d}": {"source": "site", "reward": reward}
            for day, reward in enumerate((None, 13866, 13866, 9268, 11564, 2360, 13864, 16155), start=1)
        }
        history["2025-12-24"] = {"reward": 99999}
        history["2026-12-08"]["source"] = "plugin"
        self.module._write_json(self.plugin._state_path(), {
            "active_uid": "123",
            "credential": self.plugin._credential_id("session=fixture-cookie"),
            "snapshot_date": "2026-12-08",
            "snapshot": {"calendar_year": 2026, "opened": 8, "status": "claimed", "reward": 16155},
            "accounts": {
                "123": {"history": history},
                "456": {"history": {"2026-12-08": {"reward": 99999}}},
            },
        })
        self.assertEqual(total_reward_text(self.plugin.get_page()), [
            "累计获得魔力", "80,943", "魔力", "本期已统计 7 天 · 1 天奖励待核验",
        ])
        self.assertEqual(self.methods, [])

    def test_pending_claim_survives_reload(self):
        """结果未知时，插件重新加载后仍只核验状态。"""
        self.timeout = True
        self.assertFalse(self.plugin.claim().success)
        self.assertIn("\u5df2\u63d0\u4ea4\u9886\u53d6\u8bf7\u6c42", str(self.plugin.get_page()))
        self.assertNotIn("\u672c\u8f6e\u9886\u53d6\u7ed3\u679c\u5f85\u6838\u9a8c", str(self.plugin.get_page()))
        restarted = self.module.KeepFrdsChristmas()
        restarted.init_plugin()
        self.assertTrue(restarted.claim().success)
        self.assertEqual(self.methods.count("POST"), 1)

    def test_unrecognized_submission_target_is_read_only(self):
        """领取表单指向其他域名时，只接受本站状态读取。"""
        self.target = "https://example.invalid/christmas.php"
        self.assertTrue(self.plugin.claim().success)
        self.assertEqual(self.methods, ["GET"])
        self.assertNotIn("\u7ad9\u70b9\u9886\u53d6\u6309\u94ae\u6682\u672a\u8bc6\u522b", str(self.plugin.get_page()))

    def test_button_for_different_date_cannot_be_submitted(self):
        """即使礼盒上显示今天的数字，日期字段不符时也不提交。"""
        page = fixture_page(False).replace('datetime="2026-12-02"', 'datetime="2026-12-03"')
        with patch.object(self.site.SiteClient, "_get_page", return_value=page):
            self.assertTrue(self.plugin.claim().success)
        self.assertEqual(self.methods, [])
        self.assertNotIn("\u7ad9\u70b9\u9886\u53d6\u6309\u94ae\u6682\u672a\u8bc6\u522b", str(self.plugin.get_page()))

    def test_frontend_routes_with_moviepilot_prefix(self):
        """按宿主的实例前缀规则注册插件接口并请求真实前端路径。"""
        app = FastAPI()
        for api in self.plugin.get_api():
            api.pop("auth")
            api["path"] = f"/api/v1/plugin/KeepFrdsChristmas{api['path']}"
            app.add_api_route(**api)
        with TestClient(app, headers={"Authorization": "Bearer fixture-admin"}) as client:
            for button in ("刷新状态", "领取今日礼盒"):
                node = next(node for node in view_nodes(self.plugin.get_page()) if node.get("text") == button)
                action = node["events"]["click"]["api"]
                self.assertEqual(action.count("KeepFrdsChristmas"), 1)
                path = "/api/v1/" + action
                self.assertEqual(client.post(path, headers={"Authorization": "Bearer guest"}).status_code, 403)
                response = client.post(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(set(response.json()), {"success", "message", "data"})
                self.assertIs(response.json()["success"], True)
                self.assertIsNone(response.json()["data"])
            tile = next(node for node in view_nodes(self.plugin.get_page()) if node.get("props", {}).get("data-gift-day") == 2)
            response = client.post("/api/v1/" + tile["events"]["click"]["api"])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"success": True, "message": "礼盒详情已读取。", "data": {
                "day": 2, "reward": 2511, "likes": 140, "formula": "基础 100 + 示例奖励", "prompt": "示例提示词",
                "liked": False, "can_like": True,
            }})
            missing = client.post("/api/v1/plugin/KeepFrdsChristmas/gift/1").json()
            self.assertEqual(missing, {"success": False, "message": "此日期尚无可回看的礼盒。", "data": None})
            like_path = "/api/v1/plugin/KeepFrdsChristmas/gift/2/like"
            self.assertEqual(client.post(like_path, json={"liked": True}, headers={"Authorization": "Bearer guest"}).status_code, 403)
            liked = client.post(like_path, json={"liked": True}).json()
            self.assertTrue(liked["success"])
            self.assertTrue(liked["data"]["liked"])
            self.assertEqual(liked["data"]["likes"], 141)
            self.assertNotIn("fixture-like-token", str(liked))
            self.assertIn("141 人点赞", str(self.plugin.get_page()))
            self.assertTrue(client.post(like_path, json={"liked": True}).json()["success"])
            unliked = client.post(like_path, json={"liked": False}).json()
            self.assertTrue(unliked["success"])
            self.assertFalse(unliked["data"]["liked"])
            self.assertEqual(unliked["data"]["likes"], 140)
            self.assertEqual(self.like_actions, ["like", "unlike"])

    def test_unsupported_like_target_stays_read_only(self):
        self.claimed = True
        self.like_target = "https://example.invalid/christmas.php"
        note = self.plugin.gift(2)
        self.assertEqual(note.data.likes, 140)
        self.assertFalse(note.data.can_like)
        response = self.plugin.set_gift_like(2, self.module.GiftLikeRequest(liked=True))
        self.assertFalse(response.success)
        self.assertNotIn("POST", self.methods)

    def test_unverified_like_is_not_repeated(self):
        self.claimed = True
        self.like_unconfirmed = True
        response = self.plugin.set_gift_like(2, self.module.GiftLikeRequest(liked=True))
        self.assertFalse(response.success)
        self.assertIn("尚未确认点赞状态", response.message)
        self.assertEqual(self.methods, ["GET", "GET", "POST", "GET"])

    def test_countdown_uses_the_beijing_christmas_boundary(self):
        self.now = datetime(2026, 12, 24, 15, 59, 58, 250000, tzinfo=timezone.utc)
        countdown = [node for node in view_nodes(self.plugin.get_page()) if node["component"] == "FrdsCountdown"]
        self.assertEqual([node["props"]["remainingMs"] for node in countdown], [1750])
        self.now += timedelta(seconds=2)
        self.assertFalse(any(node["component"] == "FrdsCountdown" for node in view_nodes(self.plugin.get_page())))

    def test_beijing_day_and_opened_gift_details(self):
        """UTC 仍为 12 月 1 日时，核验并高亮北京时间 12 月 2 日。"""
        self.now = datetime(2026, 12, 1, 16, 5, tzinfo=timezone.utc)
        self.claimed = True
        self.assertTrue(self.plugin.refresh().success)
        self.assertFalse(self.plugin.gift(1).success)
        self.assertEqual(self.note_requests, [])
        gift = self.plugin.gift(2)
        self.assertTrue(gift.success)
        nodes = list(view_nodes(self.plugin.get_page()))
        tiles = [node for node in nodes if "data-gift-day" in node.get("props", {})]
        self.assertEqual([tile["props"]["data-gift-day"] for tile in tiles], list(range(1, 25)))
        self.assertEqual(tiles[1]["props"]["aria-current"], "date")
        self.assertEqual(tiles[1]["events"]["click"]["api"], "plugin/KeepFrdsChristmas/gift/2")
        self.assertEqual(self.note_requests, ["2"])
        self.assertIn("2026-12-02 · 北京时间", str(nodes))
        self.assertNotIn("示例提示词", str(nodes))
        self.assertNotIn("fixture-like-token", gift.model_dump_json())
        self.assertNotIn("POST", self.methods)

    def test_gift_rejects_a_note_for_another_day(self):
        """站点回错日期时，详情弹窗不展示其他礼盒的内容。"""
        markup = fixture_page(True, show_note=True).replace("12 月 2 日礼盒", "12 月 6 日礼盒")
        with patch.object(self.site.SiteClient, "_get_page", return_value=markup):
            response = self.plugin.gift(2)
        self.assertFalse(response.success)
        self.assertIsNone(response.data)
        self.assertIn("日期与所选日期不符", response.message)

    def test_run_once_is_consumed_with_daily_disabled(self):
        """一次性开关保存时复位，日常任务关闭时也可以执行。"""
        self.plugin.init_plugin({"enabled": False, "run_once": True})
        self.assertFalse(self.plugin.saved_config["run_once"])
        jobs = self.plugin.get_service()
        self.assertEqual([job["id"] for job in jobs], ["KeepFrdsChristmas.Once"])
        self.assertEqual(jobs[0]["trigger"].run_date, self.now + timedelta(seconds=2))
        self.assertTrue(jobs[0]["func"]().success)
        self.assertFalse(jobs[0]["func"]().success)
        self.assertFalse(self.plugin.get_state())
        self.assertEqual(self.methods, ["GET", "POST", "GET"])

    def test_logfile_exists_before_any_site_request_and_survives_reload(self):
        """初次打开日志时文件已存在，重新加载不会覆盖历史。"""
        self.assertEqual(self.methods, [])
        self.assertTrue(self.logfile.is_file())
        self.logfile.write_text("历史日志\n", encoding="utf-8")
        self.plugin.init_plugin()
        self.assertEqual(self.logfile.read_text(encoding="utf-8"), "历史日志\n")

    def test_normal_refresh_emits_sanitized_log(self):
        """正常核验也写出可供排查的结果，且不写入 Cookie。"""
        self.claimed = True
        with self.assertLogs(self.module.logger.name, level="INFO") as logs:
            self.assertTrue(self.plugin.refresh().success)
        messages = "\n".join(logs.output)
        self.assertIn("2026-12-02 刷新礼盒状态：今日礼盒已领取", messages)
        self.assertNotIn("fixture-cookie", messages)

    def test_enabled_mp_proxy_without_configuration_fails_closed(self):
        self.module.settings.PROXY = None
        self.plugin.init_plugin({"enabled": True, "use_proxy": True})
        result = self.plugin.refresh()
        self.assertFalse(result.success)
        self.assertIn("未配置可用代理", result.message)
