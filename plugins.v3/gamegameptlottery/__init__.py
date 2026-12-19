"""GameGamePT automatic wheel for MoviePilot V3."""

from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo

import requests
from app.db.oper.site import SiteOper
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

try:
    from app.schemas.types import MessageType
except ImportError:
    from app.schemas.types import NotificationType as MessageType

from . import storage, ui
from .site import (
    DOMAINS,
    DrawRejected,
    SiteError,
    Snapshot,
    WheelClient,
    amount,
    cookie_values,
)
from .storage import StorageError

BEIJING = ZoneInfo("Asia/Shanghai")
DEFAULTS = {
    "enabled": False,
    "cron": "0 9 * * *",
    "daily_target": 1,
    "interval": 5,
    "reserve": "10000",
    "max_cost": "1000",
    "notify": True,
    "cookie_source": "site",
    "cookie": "",
    "clear_cookie": False,
    "user_agent": "",
    "use_proxy": False,
    "check_once": False,
    "run_once": False,
    "acknowledge_pending": False,
}
ONCE_ACTIONS = {"check_once": "check", "run_once": "draw", "acknowledge_pending": "acknowledge"}


def _now():
    return datetime.now(BEIJING)


def _flag(value):
    return str(value).strip().lower() in {"true", "1", "yes", "on"}


def _validate(values):
    for key, lower, upper, label in (
        ("daily_target", 1, 100, "每日目标"), ("interval", 5, 300, "单抽间隔"),
    ):
        value = amount(values[key])
        if value != int(value) or not lower <= value <= upper:
            raise SiteError(f"{label}须为 {lower} 至 {upper} 之间的整数。")
        values[key] = int(value)
    for key in ("reserve", "max_cost"):
        values[key] = format(amount(values[key]), "f")
    if values["cookie_source"] not in ("site", "custom"):
        raise SiteError("请选择 MoviePilot 站点管理或自定义 Cookie。")
    values["user_agent"] = str(values["user_agent"] or "").strip()
    if any(ord(char) < 32 or ord(char) > 126 for char in values["user_agent"]):
        raise SiteError("User-Agent 格式无效。")
    try:
        return CronTrigger.from_crontab(str(values["cron"]).strip(), timezone=BEIJING)
    except ValueError as exc:
        raise SiteError("定时设置无效，请填写五段 Cron 表达式。") from exc


class GameGamePTLottery(_PluginBase):
    plugin_name = "GameGamePT 自动抽奖"
    plugin_desc = "GGPT 幸运大转盘定时抽奖，支持魔力保留、结果通知和每日奖品统计。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/Moviepilot_A.png"
    plugin_version = "1.0.1"
    plugin_author = "xchenya"
    author_url = "https://github.com/xchenya"
    plugin_config_prefix = "gamegameptlottery_"
    plugin_order = 34
    auth_level = 2

    def __init__(self):
        super().__init__()
        self._lifecycle = threading.RLock()
        self._cancel = threading.Event()
        self._generation = 0
        self._config = dict(DEFAULTS)
        self._trigger = self._once = self._once_at = None
        self._error = ""

    def init_plugin(self, config=None):
        """Refresh the service generation and consume one-shot settings once."""
        with self._lifecycle:
            self._cancel.set()
            self._cancel = threading.Event()
            self._generation += 1
            self._trigger = self._once = self._once_at = None
            self._error = ""
            incoming = config or {}
            values = {key: incoming.get(key, default) for key, default in DEFAULTS.items()}
            actions = [action for key, action in ONCE_ACTIONS.items() if _flag(values[key])]
            supplied = str(values["cookie"] or "").strip()
            clear_cookie = _flag(values["clear_cookie"])
            for key in ("enabled", "notify", "use_proxy"):
                values[key] = _flag(values[key])
            values.update({key: False for key in ONCE_ACTIONS})
            values.update(cookie="", clear_cookie=False)
            self._config = values
            try:
                if actions or incoming.get("cookie") or clear_cookie:
                    try:
                        saved = self.update_config(dict(values))
                    except Exception as exc:
                        raise StorageError("保存一次性设置失败，请重新保存。") from exc
                    if saved is False:
                        raise StorageError("保存一次性设置失败，请重新保存。")
                if clear_cookie:
                    self._credentials_path().unlink(missing_ok=True)
                elif supplied:
                    cookie_values(supplied)
                    storage.write(self._credentials_path(), {"cookie": supplied})
                self._trigger = _validate(values)
                if len(actions) > 1:
                    raise SiteError("每次保存请选择一项临时操作。")
                if actions:
                    self._once = actions[0]
                    self._once_at = _now() + timedelta(seconds=3)
            except (SiteError, StorageError) as exc:
                self._error = str(exc)
            except OSError:
                self._error = "无法清除自定义 Cookie，请检查数据目录权限。"
            if self._error:
                logger.warning(f"{self.plugin_name}：{self._error}")

    def get_state(self):
        with self._lifecycle:
            return not self._error and not self._cancel.is_set() and bool(self._config["enabled"] or self._once)

    def get_service(self):
        with self._lifecycle:
            if not self.get_state():
                return []
            jobs = []
            for suffix, title, trigger, once in (
                ("Daily", "GGPT 每日抽奖", self._trigger if self._config["enabled"] else None, False),
                ("Once", "GGPT 保存后运行", DateTrigger(run_date=self._once_at) if self._once else None, True),
            ):
                if trigger is not None:
                    jobs.append({
                        "id": f"{self.__class__.__name__}.{suffix}",
                        "name": title,
                        "trigger": trigger,
                        "func": partial(self.run, generation=self._generation, once=once),
                        "kwargs": {"max_instances": 1, "coalesce": True, "misfire_grace_time": 120},
                    })
            return jobs

    def stop_service(self):
        with self._lifecycle:
            self._cancel.set()
            self._once = self._once_at = None

    @staticmethod
    def get_command():
        return []

    def get_api(self):
        return []

    def get_form(self):
        return ui.form(), dict(DEFAULTS)

    def get_page(self):
        try:
            return ui.page(storage.load(self._state_path()), _now().date().isoformat(), self._error)
        except StorageError as exc:
            return ui.page({}, _now().date().isoformat(), str(exc))

    def _credentials_path(self):
        return self.get_data_path() / "credentials.json"

    def _state_path(self):
        return self.get_data_path() / "wheel-state.json"

    def _session(self, config):
        site, raw = None, ""
        if config["cookie_source"] == "custom":
            try:
                raw = json.loads(self._credentials_path().read_text(encoding="utf-8"))["cookie"]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise SiteError("请在插件配置中保存自定义 GameGamePT Cookie。") from exc
            if not isinstance(raw, str):
                raise SiteError("自定义 GameGamePT Cookie 无法读取。")
        else:
            oper = SiteOper()
            for domain in DOMAINS:
                candidate = oper.get_by_domain(domain)
                raw = str(getattr(candidate, "cookie", "") or "").strip()
                if raw and raw.lower() != "cookie":
                    site = candidate
                    break
            if site is None:
                raise SiteError("请在 MoviePilot 站点管理中更新 GameGamePT Cookie。")
        cookies = cookie_values(raw)
        user_agent = (config["user_agent"] or getattr(site, "ua", None)
                      or getattr(settings, "USER_AGENT", None) or "Mozilla/5.0")
        session = requests.Session()
        session.trust_env = False
        for name, value in cookies.items():
            session.cookies.set(name, value, domain=DOMAINS[0], path="/")
        session.headers["User-Agent"] = user_agent
        if config["use_proxy"]:
            proxy = getattr(settings, "PROXY", None)
            if not isinstance(proxy, dict) or not proxy:
                session.close()
                raise SiteError("已启用 MP 代理，但 MP 未配置可用代理")
            session.proxies.update(proxy)
        return session

    def run(self, generation, once=False):
        """Enter the native MP scheduler through a current, unconsumed job."""
        with self._lifecycle:
            if self._error or self._cancel.is_set() or generation != self._generation:
                return False, "任务已失效。"
            action = self._once if once else "draw" if self._config["enabled"] else None
            if not action:
                return False, "任务已停用或已经执行。"
            if once:
                self._once = self._once_at = None
            config, cancel = dict(self._config), self._cancel
        try:
            with storage.exclusive(self._state_path().with_suffix(".lock")) as acquired:
                if not acquired:
                    return False, "GameGamePT 抽奖任务正在运行。"
                if cancel.is_set():
                    return False, "任务已停止。"
                return self._operate(config, cancel, action)
        except (OSError, StorageError) as exc:
            message = str(exc) if isinstance(exc, StorageError) else "插件数据目录不可用。"
            logger.error(f"{self.plugin_name}：{message}")
            return False, message

    def _operate(self, config, cancel, action):
        path = self._state_path()
        state = storage.load(path)
        started = _now()
        today = started.date().isoformat()
        prizes = Counter()
        ok = True
        try:
            if action == "draw" and state["pending"]:
                raise SiteError("有一抽结果待核对，抽奖已暂停。")
            with self._session(config) as session:
                client = WheelClient(session)
                snapshot = client.read()
                self._observe(state, snapshot)
                if cancel.is_set():
                    message = "任务已停止。"
                elif action == "acknowledge":
                    pending = state["pending"]
                    if not pending:
                        message = "当前没有待核对的抽奖。"
                    elif pending["key"].split(":", 1)[0] != snapshot.uid:
                        raise SiteError("请使用待核对抽奖所属账号解除暂停。")
                    else:
                        state["pending"] = None
                        message = "已解除暂停，原请求保留其每日额度占用。"
                elif action == "check":
                    message = "连接正常，已更新站点余额、单抽费用及今日用量。"
                else:
                    message = self._draw_series(client, snapshot, state, today, config, cancel, prizes)
        except SiteError as exc:
            ok, message = False, str(exc)
        except (StorageError, OSError):
            raise
        except Exception:  # noqa: BLE001 - Keep raw host and HTTP errors out of saved results.
            ok, message = False, "任务异常停止，请核对站点记录及插件配置。"
        cutoff = (started.date() - timedelta(days=60)).isoformat()
        pending_key = state["pending"]["key"] if state["pending"] else None
        state["days"] = {
            key: day for key, day in state["days"].items()
            if key == pending_key or key.rsplit(":", 1)[-1] >= cutoff
        }
        state["last"] = {"time": _now().strftime("%Y-%m-%d %H:%M:%S"), "ok": ok, "message": message}
        storage.write(path, state)
        draws = sum(prizes.values())
        log = logger.info if ok else logger.warning
        log(f"{self.plugin_name}：本次确认 {draws} 抽。{message}")
        if action == "draw" and config["notify"] and (draws or not ok):
            self._notify(prizes, message)
        return ok, f"本次确认 {draws} 抽。{message}" if action == "draw" else message

    @staticmethod
    def _observe(state, snapshot: Snapshot):
        latest = snapshot.latest
        state["snapshot"] = {
            "uid": snapshot.uid, "time": _now().strftime("%Y-%m-%d %H:%M:%S"),
            "balance": format(snapshot.balance, "f"), "price": format(snapshot.price, "f"),
            "used": snapshot.used, "limit": snapshot.limit, "ready": snapshot.ready,
            "latest": {"time": latest.time, "prize": latest.prize, "cost": format(latest.cost, "f")}
            if latest else None,
        }

    def _draw_series(self, client, snapshot, state, today, config, cancel, prizes):
        path = self._state_path()
        key = f"{snapshot.uid}:{today}"
        daily = state["days"].setdefault(key, storage.empty_day())
        reserve, max_cost = amount(config["reserve"]), amount(config["max_cost"])
        while not cancel.is_set():
            if _now().date().isoformat() != today:
                return "已跨过北京时间零点，本轮结束。"
            if daily["attempted"] >= config["daily_target"]:
                return "已达到插件今日目标。"
            if not snapshot.ready:
                return "站点当前不可抽奖。"
            if snapshot.limit > 0 and snapshot.used >= snapshot.limit:
                return "已达到站点今日抽奖上限。"
            if snapshot.price > max_cost:
                return "站点单抽费用超过设置的上限。"
            if snapshot.balance < reserve + snapshot.price:
                return "余额不足以覆盖保留魔力和单抽费用。"

            daily["attempted"] += 1
            state["pending"] = {"key": key, "time": _now().strftime("%Y-%m-%d %H:%M:%S")}
            storage.write(path, state)
            if cancel.is_set() or _now().date().isoformat() != today:
                daily["attempted"] -= 1
                state["pending"] = None
                return "任务已停止。"
            try:
                prize = client.draw()
            except DrawRejected:
                state["pending"] = None
                raise
            daily["prizes"][prize] = daily["prizes"].get(prize, 0) + 1
            state["pending"] = None
            storage.write(path, state)
            prizes[prize] += 1
            logger.info(f"{self.plugin_name}：抽中 {prize}。")

            if cancel.is_set():
                break
            if daily["attempted"] < config["daily_target"] and cancel.wait(config["interval"]):
                break
            fresh = client.read()
            if fresh.uid != snapshot.uid:
                raise SiteError("读取到的登录账号已变化，本轮结束。")
            self._observe(state, fresh)
            # The current wheel can report zero cost in personal history.
            entry = fresh.latest
            if entry and fresh.used == snapshot.used + 1 and entry != snapshot.latest and entry.prize == prize:
                daily["spent"] = format(amount(daily["spent"]) + entry.cost, "f")
                daily["verified"] += 1
            snapshot = fresh
        return "任务已停止，已确认的奖品已记录。"

    def _notify(self, prizes, message):
        lines = [f"本次确认 {sum(prizes.values())} 抽", message]
        lines.extend(f"{label} ×{count}" for label, count in prizes.most_common())
        try:
            self.post_message(mtype=MessageType.Plugin, title=self.plugin_name, text="\n".join(lines))
        except Exception:  # noqa: BLE001 - Notification failures leave the saved result intact.
            logger.warning(f"{self.plugin_name}：发送抽奖汇总通知失败。")
