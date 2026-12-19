"""PT@KEEPFRDS 圣诞礼盒的 MoviePilot v3 插件。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from fastapi import Depends
from pydantic import BaseModel, StrictBool

from app.api.dependencies.auth import get_current_active_superuser
from app.db.oper.site import SiteOper
from app.schemas.response import Response
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase

try:
    from app.schemas.types import MessageType
except ImportError:
    from app.schemas.types import NotificationType as MessageType

from .site import GIFT_COUNT, ClaimUnverified, SiteClient, SiteError
from .ui import make_form, make_page


BEIJING = ZoneInfo("Asia/Shanghai")
DOMAINS = ("pt.keepfrds.com", "keepfrds.com")
DEFAULTS = {
    "enabled": False,
    "run_once": False,
    "cron": "12 8 * * *",
    "cookie_source": "site",
    "custom_cookie": "",
    "clear_cookie": False,
    "use_proxy": False,
    "notify": False,
}


def _flag(value):
    """将 MP 表单值转换为开关。"""
    return str(value).strip().lower() in {"true", "1", "yes", "on"}


def _read_json(path: Path):
    """读取本地数据，缺失时返回空字典。"""
    try:
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return {}


def _write_json(path: Path, value):
    """用仅当前用户可读写的文件原子替换本地数据。"""
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _in_season(day):
    """活动使用北京时间的十二月一日至二十四日。"""
    return day.month == 12 and day.day <= GIFT_COUNT


def _clock(now):
    """按北京时间记录已经发生的操作。"""
    return now.strftime("%Y-%m-%d %H:%M:%S")


def _prepare_log_file():
    """为 MP 的日志查看器准备文件，后续由宿主写入和轮转。"""
    log_root = getattr(settings, "LOG_PATH", None)
    if not log_root:
        return
    module_parts = __name__.split(".")
    module_name = (
        module_parts[2]
        if len(module_parts) >= 3 and module_parts[:2] == ["app", "plugins"]
        else Path(__file__).parent.name
    )
    path = Path(log_root) / "plugins" / f"{module_name}.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o640, exist_ok=False)
    except FileExistsError:
        pass
    except OSError:
        logger.warning("无法初始化礼盒插件日志文件，请检查 MoviePilot 日志目录的写入权限。")


class GiftDetails(BaseModel):
    """站点已领取礼盒的详情和点赞状态。"""

    day: int
    reward: int | None
    likes: int | None
    liked: bool | None
    can_like: bool
    formula: str
    prompt: str


class GiftLikeRequest(BaseModel):
    """客户端请求的目标点赞状态。"""

    liked: StrictBool


class KeepFrdsChristmas(_PluginBase):
    """通过 MP 站点或自定义 Cookie 核验和领取每日礼盒。"""

    plugin_name = "FRDS 圣诞礼盒签到"
    plugin_desc = "定时领取圣诞日历礼盒，查看今日奖励和最近领取记录。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/Moviepilot_A.png"
    plugin_version = "1.3.5"
    plugin_author = "xchenya"
    author_url = "https://github.com/xchenya"
    plugin_config_prefix = "keepfrdschristmas_"
    plugin_order = 33
    auth_level = 2

    def __init__(self):
        super().__init__()
        self._operation = threading.Lock()
        self._config = dict(DEFAULTS)
        self._config_error = None
        self._trigger = None
        self._once_at = None
        self._generation = 0
        self._stopped = False

    def init_plugin(self, config=None):
        """加载配置，将自定义 Cookie 从可回显的表单配置移出。"""
        with self._operation:
            self._generation += 1
            self._stopped = False
            incoming = {**DEFAULTS, **(config or {})}
            public = dict(DEFAULTS)
            for key in ("enabled", "notify", "use_proxy"):
                public[key] = _flag(incoming[key])
            if incoming["cookie_source"] in ("site", "custom"):
                public["cookie_source"] = incoming["cookie_source"]
            public["cron"] = str(incoming["cron"] or DEFAULTS["cron"]).strip()
            self._trigger = None
            self._once_at = None
            self._config_error = None

            supplied = str(incoming["custom_cookie"] or "")
            clear = _flag(incoming["clear_cookie"])
            run_once = _flag(incoming["run_once"])
            if supplied or clear or run_once:
                try:
                    if self.update_config(public) is False:
                        raise OSError("MoviePilot configuration update failed")
                except Exception:
                    self._config_error = "保存设置失败，请重新保存后运行。"
            if not self._config_error and (supplied or clear):
                try:
                    path = self._cookie_path()
                    if clear:
                        path.unlink(missing_ok=True)
                    elif re.search(r"[\x00-\x1f\x7f]", supplied.strip()) or "=" not in supplied:
                        self._config_error = "自定义 Cookie 格式不正确，请填写浏览器请求头中的 Cookie。"
                    else:
                        _write_json(path, {"cookie": supplied.strip()})
                except Exception:
                    self._config_error = "保存自定义 Cookie 失败，请检查插件数据目录。"
            self._config = public
            if run_once and not self._config_error:
                self._once_at = datetime.now(BEIJING) + timedelta(seconds=2)
            try:
                self._trigger = CronTrigger.from_crontab(public["cron"], timezone=BEIJING)
            except ValueError:
                if not self._config_error:
                    self._config_error = "定时设置无效，请填写五段 Cron 表达式。"
            _prepare_log_file()
            if self._config_error:
                logger.warning("礼盒插件设置异常：%s", self._config_error)
            else:
                logger.info(
                    "礼盒插件 v%s 已加载，定时领取%s。",
                    self.plugin_version, "已开启" if public["enabled"] else "已关闭",
                )

    def get_state(self):
        """向 MP 报告本次运行或定时任务的启用状态。"""
        daily = self._config["enabled"] and self._trigger is not None and not self._config_error
        return not self._stopped and (self._once_at is not None or daily)

    def get_service(self):
        """由 MoviePilot 调度每日任务和一次性任务。"""
        if not self.get_state():
            return []
        jobs = []
        if self._config["enabled"] and self._trigger is not None and not self._config_error:
            jobs.append({
                "id": f"{type(self).__name__}.Daily",
                "name": self.plugin_name,
                "trigger": self._trigger,
                "func": partial(self._operate, claim=True, generation=self._generation),
                "kwargs": {"max_instances": 1, "coalesce": True, "misfire_grace_time": 900},
            })
        if self._once_at is not None:
            jobs.append({
                "id": f"{type(self).__name__}.Once",
                "name": f"{self.plugin_name} · 保存后运行",
                "trigger": DateTrigger(run_date=self._once_at),
                "func": partial(self._operate, claim=True, generation=self._generation, once=True),
                "kwargs": {"max_instances": 1, "misfire_grace_time": 60},
            })
        return jobs

    def stop_service(self):
        """阻止旧任务发起新的领取。"""
        self._stopped = True
        self._once_at = None

    def get_api(self):
        """声明由 MP 加上实例前缀的管理员接口。"""
        return [{
            "path": path,
            "endpoint": endpoint,
            "methods": ["POST"],
            "auth": "bear",
            "dependencies": [Depends(get_current_active_superuser)],
            "response_model": model,
            "summary": summary,
        } for path, endpoint, summary, model in (
            ("/refresh", self.refresh, "刷新礼盒状态", Response[None]),
            ("/claim", self.claim, "领取今日礼盒", Response[None]),
            ("/gift/{day}", self.gift, "查看已领取礼盒", Response[GiftDetails]),
            ("/gift/{day}/like", self.set_gift_like, "设置礼盒点赞状态", Response[GiftDetails]),
        )]

    @classmethod
    def get_render_mode(cls):
        """用版本化组件加载状态页与详情弹窗。"""
        return "vue", f"dist/assets-v{cls.plugin_version}"

    def get_form(self):
        """返回原生配置页及空白的 Cookie 输入框。"""
        return make_form(), dict(DEFAULTS)

    def get_page(self):
        """根据本地核验结果渲染详情页。"""
        now = datetime.now(BEIJING)
        state = self._empty_state(now)
        try:
            cookie, _ = self._credential()
            data = _read_json(self._state_path())
            if data.get("credential") == self._credential_id(cookie):
                state.update(self._visible_state(data, now))
        except SiteError as exc:
            if _in_season(now):
                state.update(status="unconfigured", notice=str(exc))
        except (OSError, ValueError):
            state.update(error="读取本地记录失败，请检查插件数据目录。")
        except Exception:
            state.update(error="读取 MoviePilot 站点配置失败。")
        if self._config_error and not state.get("error"):
            state["error"] = self._config_error
        return make_page(state, plugin_id=type(self).__name__)

    def refresh(self) -> Response[None]:
        """核验当前活动页，不触发领取。"""
        return self._operate(claim=False)

    def claim(self) -> Response[None]:
        """执行一次有领取资格核验的签到。"""
        return self._operate(claim=True)

    def gift(self, day: int) -> Response[GiftDetails]:
        """读取指定日期已经领取的礼盒。"""
        if not 1 <= day <= GIFT_COUNT:
            return Response(success=False, message="礼盒日期不在 12 月 1–24 日内。")
        return self._operate(claim=False, note_day=day)

    def set_gift_like(self, day: int, request: GiftLikeRequest) -> Response[GiftDetails]:
        """为指定日期的已领取礼盒点赞或取消点赞。"""
        if not 1 <= day <= GIFT_COUNT:
            return Response(success=False, message="礼盒日期不在 12 月 1–24 日内。")
        return self._operate(claim=False, note_day=day, liked=request.liked)

    def _cookie_path(self):
        """返回插件专用 Cookie 文件路径。"""
        return self.get_data_path() / "credentials.json"

    def _state_path(self):
        """返回插件核验和领取记录路径。"""
        return self.get_data_path() / "calendar.json"

    def _credential(self):
        """读取明确选择的 Cookie 来源。"""
        site = None
        if self._config["cookie_source"] == "custom":
            cookie = _read_json(self._cookie_path()).get("cookie", "")
            missing = "请在插件配置中填写自定义 Cookie。"
        else:
            sites = SiteOper()
            cookie = ""
            for domain in DOMAINS:
                candidate = sites.get_by_domain(domain)
                candidate_cookie = str(getattr(candidate, "cookie", "") or "").strip()
                if candidate_cookie.lower() not in ("", "cookie"):
                    cookie, site = candidate_cookie, candidate
                    break
            missing = "请在 MoviePilot 站点管理中添加 FRDS 并填写 Cookie。"
        if not cookie:
            raise SiteError(missing)
        return cookie, str(getattr(site, "ua", "") or "")

    def _credential_id(self, cookie):
        """为缓存区分凭据和来源，避免切换账号时显示旧状态。"""
        source = self._config["cookie_source"]
        return hashlib.sha256(f"{source}\0{cookie}".encode()).hexdigest()

    def _empty_state(self, now):
        """构造无缓存时的当日状态。"""
        christmas = now.replace(month=12, day=25, hour=0, minute=0, second=0, microsecond=0)
        return {
            "status": "unknown" if _in_season(now) else "outside",
            "day": now.day,
            "year": now.year,
            "today": now.date().isoformat(),
            "countdown_ms": max(0, int((christmas - now).total_seconds() * 1000)),
            "total": GIFT_COUNT,
            "cookie_source": self._config["cookie_source"],
        }

    @staticmethod
    def _visible_state(data, now):
        """提供状态页所需的数据，过滤账号标识和领取表单。"""
        snapshot = data.get("snapshot", {})
        account = data.get("accounts", {}).get(data.get("active_uid"), {})
        records = account.get("history", {})
        dates = sorted(records, reverse=True)
        state = {key: value for key, value in snapshot.items() if key != "note"}
        if data.get("snapshot_date") != now.date().isoformat():
            for field in ("status", "reward", "likes", "notice", "can_claim", "error"):
                state.pop(field, None)
        if state.get("calendar_year") not in (None, now.year):
            for field in ("calendar", "calendar_year", "opened"):
                state.pop(field, None)

        first_gift = date(now.year, 12, 1).isoformat()
        last_gift = date(now.year, 12, GIFT_COUNT).isoformat()
        season_rewards = [
            record.get("reward") for gift_date, record in records.items()
            if first_gift <= gift_date <= last_gift
        ]
        confirmed_rewards = [reward for reward in season_rewards if type(reward) is int and reward >= 0]
        opened = state.get("opened") if state.get("calendar_year") == now.year else None
        if type(opened) is not int or not 0 <= opened <= GIFT_COUNT:
            opened = None
        claimed_days = max(len(season_rewards), opened or 0)
        state["total_reward"] = (
            sum(confirmed_rewards) if confirmed_rewards or (opened == 0 and claimed_days == 0) else None
        )
        state["reward_days"] = len(confirmed_rewards)
        state["unverified_reward_days"] = claimed_days - len(confirmed_rewards)

        state["history"] = [dict(records[key], date=key) for key in dates[:24]]
        state["last_success_at"] = next(
            (records[key]["claimed_at"] for key in dates if records[key].get("claimed_at")), None
        )
        return state

    @staticmethod
    def _remember(data, result, now, claimed_at=None, error=None, notice=None):
        """从站点核验更新日历，并保留已记录的真实领取时间。"""
        today = now.date().isoformat()
        uid = result["uid"]
        account = data.setdefault("accounts", {}).setdefault(uid, {})
        history = account.setdefault("history", {})
        doors = list(result.get("site_history", []))
        if result["status"] == "claimed":
            doors.append({"day": result["day"], "reward": result.get("reward")})
        for door in doors:
            key = date(result["year"], 12, door["day"]).isoformat()
            record = history.setdefault(key, {"source": "site", "claimed_at": None, "reward": None})
            if door.get("reward") is not None:
                record["reward"] = door["reward"]
        if claimed_at:
            history[today].update(claimed_at=claimed_at, source="plugin")
        for key in sorted(history, reverse=True)[48:]:
            del history[key]
        if result["status"] == "claimed" or account.get("pending") != today:
            account.pop("pending", None)

        snapshot = {key: result.get(key) for key in ("status", "opened", "total", "reward", "likes", "can_claim", "calendar")}
        snapshot["calendar_year"] = result["year"]
        if account.get("pending") == today:
            snapshot["can_claim"] = False
            notice = "本轮领取结果待核验，可刷新状态或到站点查看。"
        elif result["status"] == "available" and not result.get("can_claim"):
            notice = "站点领取按钮暂未识别，可打开活动页手动领取。"
        snapshot.update(checked_at=_clock(now), error=error, notice=notice)
        data.update(active_uid=uid, snapshot_date=today, snapshot=snapshot)

    def _operate(self, claim, generation=None, once=False, note_day=None, liked=None) -> Response[None] | Response[GiftDetails]:
        """串行处理手动刷新、手动领取及定时任务。"""
        if not self._operation.acquire(blocking=once):
            return Response(success=False, message="已有礼盒任务正在运行。")
        try:
            now = datetime.now(BEIJING)
            if self._stopped or (generation is not None and generation != self._generation):
                return Response(success=False, message="任务已停止。")
            if once:
                if self._once_at is None:
                    return Response(success=False, message="一次性任务已运行。")
                self._once_at = None
            action = "刷新礼盒状态"
            if claim:
                action = "保存后运行一次" if once else "核验并领取今日礼盒"
            elif liked is not None:
                action = f"{'点赞' if liked else '取消点赞'} 12 月 {note_day} 日礼盒"
            elif note_day is not None:
                action = f"查看 12 月 {note_day} 日礼盒"
            if not _in_season(now) and (claim or now.month != 12):
                return Response(success=note_day is None, message="活动领取期为北京时间 12 月 1–24 日。")
            cookie, user_agent = self._credential()
            result = self._run_site(claim, now, cookie, user_agent, note_day, liked)
            log_result = logger.info if result.success else logger.warning
            log_result("%s %s：%s", now.date(), action, result.message)
            return result
        except SiteError as exc:
            logger.warning(f"{self.plugin_name}：{exc}")
            return Response(success=False, message=str(exc))
        except Exception:
            logger.error(f"{self.plugin_name}：处理礼盒状态失败，请检查插件数据目录和站点配置。")
            return Response(success=False, message="处理礼盒状态失败。")
        finally:
            self._operation.release()

    def _run_site(self, claim, now, cookie, user_agent, note_day=None, liked=None) -> Response[None] | Response[GiftDetails]:
        """先读取当天礼盒，按需提交一次并独立回读。"""
        path = self._state_path()
        data = _read_json(path)
        credential = self._credential_id(cookie)
        today = now.date().isoformat()
        if data.get("credential") != credential:
            data = {"credential": credential, "accounts": data.get("accounts", {})}
        proxies = getattr(settings, "PROXY", None) if self._config["use_proxy"] else None
        if self._config["use_proxy"] and (not isinstance(proxies, dict) or not proxies):
            raise SiteError("已启用 MP 代理，但 MP 未配置可用代理")
        try:
            with SiteClient(cookie, user_agent=user_agent, proxies=proxies) as client:
                result = client.read(now)
                checked = datetime.now(BEIJING)
                self._remember(data, result, now)
                data["snapshot"]["checked_at"] = _clock(checked)
                if note_day is not None:
                    try:
                        if liked is None:
                            details = client.read_note(result, note_day, checked)
                        else:
                            details = client.set_like(result, note_day, checked, liked)
                        note = GiftDetails.model_validate(details)
                    except SiteError as exc:
                        data["snapshot"]["error"] = str(exc)
                        _write_json(path, data)
                        return Response(success=False, message=str(exc))
                    if note.likes is not None:
                        snapshot = data["snapshot"]
                        for entry in snapshot["calendar"]:
                            if entry["day"] == note_day:
                                entry["likes"] = note.likes
                                break
                        if result["day"] == note_day:
                            snapshot["likes"] = note.likes
                    _write_json(path, data)
                    message = "礼盒详情已读取。" if liked is None else "礼盒点赞状态已核验。"
                    return Response[GiftDetails](success=True, message=message, data=note)
                account = data["accounts"][result["uid"]]
                if (not claim or self._stopped or result["status"] != "available"
                        or not result.get("can_claim") or account.get("pending") == today
                        or checked.date() != now.date()):
                    _write_json(path, data)
                    message = "今日礼盒已领取。" if result["status"] == "claimed" else "状态已核验。"
                    return Response(success=True, message=message)

                account["pending"] = today
                data["snapshot"]["can_claim"] = False
                data["snapshot"]["notice"] = "正在核验本轮领取结果。"
                _write_json(path, data)
                try:
                    verified = client.claim(result, checked)
                except ClaimUnverified as exc:
                    observed = getattr(exc, "state", None)
                    if observed and observed.get("uid") == result["uid"] and observed.get("day") == now.day:
                        self._remember(data, observed, now, error=str(exc))
                        data["snapshot"]["checked_at"] = _clock(datetime.now(BEIJING))
                    raise
                except SiteError:
                    account.pop("pending", None)
                    raise
        except SiteError as exc:
            snapshot = data.get("snapshot", {}) if data.get("snapshot_date") == today else {}
            snapshot.update(error=str(exc), can_claim=False)
            if data.get("accounts", {}).get(data.get("active_uid"), {}).get("pending") == today:
                snapshot["notice"] = "本轮领取结果待核验，可刷新状态或到站点查看。"
            data.update(snapshot=snapshot, snapshot_date=today)
            _write_json(path, data)
            raise

        confirmed = datetime.now(BEIJING)
        self._remember(data, verified, now, claimed_at=_clock(confirmed), notice="今日礼盒领取成功。")
        data["snapshot"]["checked_at"] = _clock(confirmed)
        _write_json(path, data)
        if self._config["notify"]:
            self._notify(verified.get("reward"), today)
        return Response(success=True, message="今日礼盒领取成功。")

    def _notify(self, reward, today):
        """通过 MP 通知渠道报告插件确认的领取。"""
        text = f"{today} 礼盒已领取"
        if reward is not None:
            text += f"\n奖励 +{reward:,} 魔力"
        try:
            self.post_message(mtype=MessageType.Plugin, title=self.plugin_name, text=text)
        except Exception:
            logger.warning(f"{self.plugin_name}：领取成功，MoviePilot 通知发送失败。")
