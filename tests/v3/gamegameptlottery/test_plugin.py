"""Offline regression tests for the scheduler entry points and the GGPT wire contract."""

import importlib
import json
import logging
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import requests

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = "app.plugins.gamegameptlottery"
PRIZE = "66 魔力值"
DAY = "2026-12-03"
PAGE = "https://www.gamegamept.com/luckywheel.php"


class Wheel:
    def __init__(self):
        self.uid = "321"
        self.balance = Decimal("11000.50")
        self.price = Decimal(1000)
        self.charge = None
        self.used = 0
        self.limit = 0
        self.ready = True
        self.latest = None
        self.requests = []
        self.reply = None
        self.read_status = 200
        self.on_post = None
        self.config_site = SimpleNamespace(cookie="session=fixture-cookie", ua="Fixture Browser")

    def page(self):
        disabled = "" if self.ready else "disabled"
        records = self.latest or ("2026-12-02 11:22:12", "1 GB 上传量", "1000.0")
        return f"""<html><body><span class="medium">欢迎回来,
          <span class="nowrap"><a class="User_Name" href="https://www.gamegamept.com/userdetails.php?id={self.uid}">用户</a></span>
          [<a href="logout.php">退出</a>]</span>
          <div class="lw-wrap"><div class="lw-title">幸运大转盘</div><div class="lw-info">
          我的魔力值：<b>{self.balance:,f}</b> &nbsp;|&nbsp;每次消耗：{self.price} 魔力值
          <br>今日已抽 {self.used} / {self.limit} 次</div>
          <button id="lw-hub" type="button">开始抽奖</button>
          <button id="lw-spin" type="button" {disabled}>开始抽奖</button>
          <button id="lw-ten" type="button">十连抽</button>
          <h3>最近中奖播报</h3><table class="lw-table"><tr><th>时间</th><th>奖品</th></tr>
          <tr><td>2026-12-03 08:00:00</td><td>其他用户 抽中 VIP 3 天</td></tr></table>
          <h3>我的中奖记录</h3><table class="lw-table"><tbody>
          <tr><th>时间</th><th>奖品</th><th>消耗</th></tr>
          <tr><td>{records[0]}</td><td>{records[1]}</td><td>{records[2]}</td></tr>
          </tbody></table></div><script>
          function spin() {{ var xhr = new XMLHttpRequest();
          xhr.open('POST', 'luckywheel.php?action=spin', true);
          xhr.send(''); }}
          </script></body></html>"""

    def request(self, session, method, url, **kwargs):
        self.requests.append((method, url, kwargs, session))
        assert kwargs["allow_redirects"] is False
        response = requests.Response()
        if method == "GET":
            assert url == PAGE
            response.status_code = self.read_status
            response._content = self.page().encode("utf-8")
            return response
        assert method == "POST" and url == f"{PAGE}?action=spin"
        assert kwargs["data"] == b""
        assert kwargs["headers"]["Origin"] == "https://www.gamegamept.com"
        assert kwargs["headers"]["Referer"] == PAGE
        assert kwargs["headers"]["X-Requested-With"] == "XMLHttpRequest"
        if self.on_post:
            self.on_post()
        if isinstance(self.reply, Exception):
            raise self.reply
        if self.reply is not None:
            response.status_code, payload = self.reply
        else:
            cost = self.price if self.charge is None else self.charge
            self.balance -= cost
            self.used += 1
            self.latest = (f"{DAY} 09:00:{self.used:02}", PRIZE, format(cost, "f"))
            response.status_code = 200
            payload = {"success": True, "data": {"prize_name": PRIZE}}
        response._content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return response

    @property
    def methods(self):
        return [call[0] for call in self.requests]


@pytest.fixture
def environment(monkeypatch, tmp_path):
    wheel = Wheel()

    class Base:
        def __init__(self):
            self.saved = {}
            self.notifications = []

        def get_data_path(self):
            return tmp_path

        def update_config(self, values):
            self.saved = dict(values)
            return True

        def post_message(self, **kwargs):
            self.notifications.append(kwargs)

    def stub(name, **attrs):
        obj = ModuleType(name)
        obj.__spec__ = ModuleSpec(name, loader=None, is_package="__path__" in attrs)
        obj.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, obj)

    for name in ("app", "app.sdk", "app.db", "app.db.oper", "app.schemas"):
        stub(name, __path__=[])
    stub("app.plugins", __path__=[str(ROOT / "plugins.v3")])
    stub("app.sdk.plugin", _PluginBase=Base)
    stub("app.sdk.config", settings=SimpleNamespace(USER_AGENT="Default UA", PROXY={"https": "http://proxy.invalid:8080"}))
    stub("app.sdk.logging", logger=logging.getLogger(__name__))
    stub("app.db.oper.site", SiteOper=lambda: SimpleNamespace(get_by_domain=lambda _: wheel.config_site))
    stub("app.schemas.types", MessageType=SimpleNamespace(Plugin="plugin"))
    monkeypatch.setattr(requests.Session, "request", lambda session, *args, **kw: wheel.request(session, *args, **kw))
    module = importlib.import_module(PLUGIN)
    clock = SimpleNamespace(now=datetime(2026, 12, 3, 9, tzinfo=module.BEIJING))
    monkeypatch.setattr(module, "_now", lambda: clock.now)
    yield module, wheel, clock
    for name in list(sys.modules):
        if name == PLUGIN or name.startswith(PLUGIN + "."):
            sys.modules.pop(name)


def launch(module, **settings):
    plugin = module.GameGamePTLottery()
    plugin.init_plugin({"reserve": 0, **settings})
    plugin._cancel.wait = lambda _: False
    return plugin


def execute(plugin, suffix="Once"):
    job = next(job for job in plugin.get_service() if job["id"].endswith("." + suffix))
    return job["func"]()


def state(module, plugin):
    return module.storage.load(plugin._state_path())


def test_check_once_and_detail_page_only_read(environment):
    module, wheel, _ = environment
    plugin = launch(module, check_once=True)
    assert plugin.get_state()
    job = plugin.get_service()[0]["func"]
    assert plugin.saved["check_once"] is False
    assert job()[0]
    assert not plugin.get_state() and not job()[0]
    detail = json.dumps(plugin.get_page(), ensure_ascii=False)
    assert "11,000.50" in detail and "1,000" in detail and "1 GB 上传量" in detail
    assert "VIP 3 天" not in detail
    assert wheel.methods == ["GET"]


def test_uses_ten_serial_posts_and_shares_daily_target_with_cron(environment):
    module, wheel, _ = environment
    wheel.limit = 11
    wheel.used = 1
    wheel.charge = Decimal(0)
    plugin = launch(module, enabled=True, run_once=True, daily_target=10)
    wheel.on_post = lambda: assert_pending(module, plugin)
    assert execute(plugin)[0]
    assert wheel.methods == ["GET"] + ["POST", "GET"] * 10
    assert execute(plugin, "Daily")[0]
    assert wheel.methods[-2:] == ["GET", "GET"] and wheel.methods.count("POST") == 10
    daily = state(module, plugin)["days"][f"321:{DAY}"]
    assert daily == {"attempted": 10, "prizes": {PRIZE: 10}, "verified": 10, "spent": "0"}
    assert len(plugin.notifications) == 1
    assert f"{PRIZE} ×10" in plugin.notifications[0]["text"]


def assert_pending(module, plugin):
    assert state(module, plugin)["pending"]["key"] == f"321:{DAY}"


@pytest.mark.parametrize("fixture,settings,message", [
    ({"limit": 2, "used": 2}, {}, "上限"),
    ({"ready": False}, {}, "当前不可抽奖"),
    ({"price": Decimal(1001)}, {}, "费用超过"),
    ({"balance": Decimal("10999.9")}, {"reserve": 10000}, "余额不足"),
])
def test_stops_before_post_if_preconditions_fail(environment, fixture, settings, message):
    module, wheel, _ = environment
    for key, value in fixture.items():
        setattr(wheel, key, value)
    plugin = launch(module, run_once=True, **settings)
    assert message in execute(plugin)[1]
    assert wheel.methods == ["GET"]


def test_refetches_balance_after_a_paid_draw(environment):
    module, wheel, _ = environment
    plugin = launch(module, run_once=True, daily_target=2, reserve=10000)
    assert "余额不足" in execute(plugin)[1]
    assert wheel.methods == ["GET", "POST", "GET"]
    daily = state(module, plugin)["days"][f"321:{DAY}"]
    assert daily["spent"] == "1000" and daily["verified"] == 1


@pytest.mark.parametrize("reply", [
    requests.Timeout("must never be printed"),
    (500, {"success": False, "message": "server error"}),
    (200, {"success": True, "data": {}}),
    (200, {"success": True, "data": {"prize_name": "<script>invalid</script>"}}),
])
def test_ambiguous_result_survives_restart_and_prevents_repost(environment, reply):
    module, wheel, _ = environment
    wheel.reply = reply
    plugin = launch(module, run_once=True, daily_target=2)
    assert not execute(plugin)[0]
    assert_pending(module, plugin)
    restart = launch(module, run_once=True, daily_target=2)
    assert not execute(restart)[0] and wheel.methods == ["GET", "POST"]

    check = launch(module, check_once=True)
    assert execute(check)[0]
    assert_pending(module, check)
    wheel.uid = "654"
    assert not execute(launch(module, acknowledge_pending=True))[0]
    assert_pending(module, check)
    wheel.uid = "321"
    assert execute(launch(module, acknowledge_pending=True))[0]
    assert state(module, restart)["pending"] is None
    assert wheel.methods.count("POST") == 1
    wheel.reply = None
    assert execute(launch(module, run_once=True, daily_target=2))[0]
    assert wheel.methods.count("POST") == 2
    assert state(module, restart)["days"][f"321:{DAY}"]["attempted"] == 2


def test_definite_site_rejection_is_reported_without_an_unknown_order(environment):
    module, wheel, _ = environment
    wheel.reply = (200, {"success": False, "message": "今日抽奖次数已达到上限"})
    plugin = launch(module, run_once=True, daily_target=2)
    ok, message = execute(plugin)
    assert not ok and "今日次数" in message
    assert wheel.methods == ["GET", "POST"]
    assert state(module, plugin)["pending"] is None


def test_readback_failure_preserves_confirmed_prize_and_quota(environment):
    module, wheel, _ = environment
    wheel.on_post = lambda: setattr(wheel, "read_status", 503)
    plugin = launch(module, run_once=True)
    assert not execute(plugin)[0]
    recorded = state(module, plugin)
    assert recorded["pending"] is None
    assert recorded["days"][f"321:{DAY}"]["prizes"] == {PRIZE: 1}
    assert recorded["days"][f"321:{DAY}"]["verified"] == 0
    wheel.read_status = 200
    execute(launch(module, run_once=True))
    assert wheel.methods.count("POST") == 1


def test_crossing_midnight_finishes_existing_draw_only(environment):
    module, wheel, clock = environment
    clock.now = clock.now.replace(hour=23, minute=59, second=59)
    wheel.on_post = lambda: setattr(clock, "now", clock.now + timedelta(seconds=2))
    plugin = launch(module, run_once=True, daily_target=3)
    assert "跨过" in execute(plugin)[1]
    assert wheel.methods.count("POST") == 1
    assert set(state(module, plugin)["days"]) == {f"321:{DAY}"}


def test_busy_or_superseded_jobs_do_not_post(environment):
    module, wheel, _ = environment
    plugin = launch(module, enabled=True)
    old_job = plugin.get_service()[0]["func"]
    with module.storage.exclusive(plugin._state_path().with_suffix(".lock")) as locked:
        assert locked
        assert not execute(launch(module, enabled=True), "Daily")[0]
    plugin.init_plugin({"enabled": False})
    assert not old_job()[0]
    assert not wheel.requests


def test_custom_cookie_stays_out_of_mp_config_and_is_sent_to_fixed_host(environment):
    module, wheel, _ = environment
    plugin = launch(module, check_once=True, cookie_source="custom", cookie="session=local-fixture",
                    user_agent="Custom Browser", use_proxy=True)
    assert plugin.saved["cookie"] == ""
    assert execute(plugin)[0]
    session = wheel.requests[0][3]
    assert session.cookies.get("session", domain="www.gamegamept.com") == "local-fixture"
    assert session.headers["User-Agent"] == "Custom Browser"
    assert session.proxies["https"] == "http://proxy.invalid:8080"
    assert not session.trust_env
    assert "local-fixture" not in plugin._state_path().read_text()
    assert "local-fixture" not in json.dumps(plugin.get_page())
    launch(module, clear_cookie=True, cookie_source="custom")
    assert not plugin._credentials_path().exists()


def test_enabled_mp_proxy_without_configuration_fails_closed(environment):
    module, _, _ = environment
    plugin = launch(module, check_once=True, cookie_source="custom", cookie="session=local-fixture",
                    use_proxy=True)
    module.settings.PROXY = None
    assert not execute(plugin)[0]
    assert "未配置可用代理" in state(module, plugin)["last"]["message"]


def test_refuses_a_changed_request_contract_and_multiple_temp_actions(environment):
    module, wheel, _ = environment
    original = wheel.page
    wheel.page = lambda: original().replace("xhr.send('');", "xhr.send(token);")
    plugin = launch(module, run_once=True)
    assert not execute(plugin)[0] and wheel.methods == ["GET"]
    conflicting = launch(module, run_once=True, check_once=True)
    assert not conflicting.get_service()
    assert conflicting.saved["run_once"] is False and conflicting.saved["check_once"] is False


def test_failed_intent_write_prevents_any_post(environment, monkeypatch):
    module, wheel, _ = environment
    plugin = launch(module, run_once=True)

    def fail_before_post(path, value):
        assert path == plugin._state_path() and value["pending"]
        raise module.storage.StorageError("test disk error")

    monkeypatch.setattr(module.storage, "write", fail_before_post)
    assert not execute(plugin)[0]
    assert wheel.methods == ["GET"]
