"""思齐魔丸重启人生 V3 插件。

本插件只调用思齐站点公开的重启人生页面接口。游戏事件由服务端随机生成，
插件负责按每个阶段的策略选择、保存结果和在不确定回执时停止，避免重复消耗魔丸。
"""
import json
import random
import re
import threading
import time
from datetime import datetime
from functools import partial
from typing import Any, Dict, List, Literal, Optional, Tuple
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field, field_validator
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings
from app.db.oper.site import SiteOper
from app.sdk.events import Event, eventmanager
from app.sdk.logging import logger
from app.schemas.types import EventType, NotificationType
from app.plugins import _PluginBase


class MowanLifeConfig(BaseModel):
    """插件可编辑配置。"""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    notify: bool = True
    run_once: bool = False
    cron: str = "0 9 * * *"
    max_runs: int = Field(default=1, ge=1, le=200)
    until_pills_exhausted: bool = False
    reserve_pills: int = Field(default=0, ge=0, le=209)
    stage1: Literal["random", "roll", "rest"] = "random"
    stage2: Literal["random", "roll", "rest"] = "random"
    stage3: Literal["random", "roll", "rest"] = "random"
    stage4: Literal["random", "roll", "rest"] = "random"
    stage5: Literal["random", "roll", "rest"] = "random"
    cookie: str = ""

    @field_validator("cron")
    @classmethod
    def valid_cron(cls, value: str) -> str:
        value = str(value or "").strip()
        if not value:
            raise ValueError("Cron 不能为空")
        CronTrigger.from_crontab(value)
        return value


class ActionResponse(BaseModel):
    success: bool
    message: str = ""


class StatsResponse(BaseModel):
    success: bool
    data: Dict[str, Any]


class ConfigResponse(BaseModel):
    success: bool
    message: str = ""
    config: Dict[str, Any]


class SiQiMowanLife(_PluginBase):
    """自动使用魔丸完成思齐重启人生。"""

    plugin_name = "思齐魔丸重启人生"
    plugin_desc = "按阶段策略自动使用魔丸重启人生，支持内卷、躺平、随机和魔丸余量保护。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/Moviepilot_A.png"
    plugin_version = "1.0.1"
    plugin_author = "xchenya"
    author_url = "https://github.com/xchenya"
    plugin_config_prefix = "siqimowanlife_"

    BASE_URL = "https://si-qi.xyz"
    LIFE_URL = f"{BASE_URL}/mowanlife.php"
    SITE_DOMAIN = "si-qi.xyz"
    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
    STAGE_NAMES = ("幼年", "少年", "青年", "中年", "老年")

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._schedule_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._session: Optional[requests.Session] = None
        self._user_agent = self.USER_AGENT
        self._enabled = False
        self._notify = True
        self._run_once = False
        self._cron = "0 9 * * *"
        self._max_runs = 1
        self._until_pills_exhausted = False
        self._reserve_pills = 0
        self._strategies = ["random"] * 5
        self._cookie = ""
        self._stats: Dict[str, Any] = {
            "history": [],
            "last_result": "尚未执行",
            "last_pills": None,
            "total_runs": 0,
            "total_profit": 0,
            "uncertain": False,
        }

    def init_plugin(self, config: Optional[Dict[str, Any]] = None, _config_lock_held: bool = False):
        config = dict(config or {})
        self.stop_service()
        self._enabled = bool(config.get("enabled", False))
        self._notify = bool(config.get("notify", True))
        self._run_once = bool(config.get("run_once", False))
        self._cron = str(config.get("cron") or "0 9 * * *").strip()
        try:
            CronTrigger.from_crontab(self._cron)
        except (TypeError, ValueError):
            self._cron = "0 9 * * *"
        self._max_runs = min(200, self.__safe_int(config.get("max_runs"), 1, 1))
        self._until_pills_exhausted = bool(config.get("until_pills_exhausted", False))
        self._reserve_pills = min(209, self.__safe_int(config.get("reserve_pills"), 0, 0))
        self._strategies = [
            self.__valid_strategy(config.get(f"stage{index}")) for index in range(1, 6)
        ]
        self._cookie = str(config.get("cookie") or "").strip()
        stats = config.get("stats")
        if isinstance(stats, dict):
            self._stats = self.__safe_stats(stats)
        self._stop_event.clear()
        if self._run_once:
            self._run_once = False
            self.__persist()
            self.__queue_run()

    def get_state(self) -> bool:
        return self._enabled

    def get_render_mode(self) -> Tuple[str, str]:
        return "vue", f"dist/assets-v{self.plugin_version}"

    def get_form(self) -> Tuple[None, Dict[str, Any]]:
        return None, self.get_config_api()

    def get_page(self) -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {"path": "/run", "endpoint": self.run_once_api, "methods": ["POST"],
             "auth": "bear", "summary": "立即运行魔丸重启人生", "response_model": ActionResponse},
            {"path": "/stats", "endpoint": self.get_stats_api, "methods": ["GET"],
             "auth": "bear", "summary": "获取重启人生统计", "response_model": StatsResponse},
            {"path": "/config", "endpoint": self.get_config_api, "methods": ["GET"],
             "auth": "bear", "summary": "获取重启人生配置"},
            {"path": "/config", "endpoint": self.save_config_api, "methods": ["POST"],
             "auth": "bear", "summary": "保存重启人生配置", "response_model": ConfigResponse},
        ]

    def get_service(self) -> List[Dict[str, Any]]:
        if not self._enabled:
            return []
        try:
            trigger = CronTrigger.from_crontab(self._cron, timezone=ZoneInfo(settings.TZ))
        except (TypeError, ValueError):
            return []
        return [{
            "id": f"{self.__class__.__name__}.Daily",
            "name": "思齐魔丸重启人生",
            "trigger": trigger,
            "func": partial(self.run, scheduled=True),
            "kwargs": {"max_instances": 1, "coalesce": True, "misfire_grace_time": 120},
        }]

    def stop_service(self):
        self._stop_event.set()

    def get_command(self) -> List[Dict[str, Any]]:
        return [{"cmd": "/siqi_mowanlife", "event": EventType.PluginAction,
                 "desc": "立即运行思齐魔丸重启人生", "category": "站点",
                 "data": {"action": "siqi_mowanlife"}}]

    def run_once_api(self) -> Dict[str, Any]:
        if not self.__queue_run():
            return {"success": False, "message": "已有重启人生任务正在执行"}
        return {"success": True, "message": "重启人生任务已启动，请刷新面板查看结果"}

    def __queue_run(self) -> bool:
        if not self._lock.acquire(blocking=False):
            return False
        try:
            self._stop_event.clear()
            threading.Thread(target=self.__run_reserved, daemon=True).start()
            return True
        except Exception:
            self._lock.release()
            raise

    def __run_reserved(self):
        """后台线程已预占锁，直接执行任务主体并在结束时释放锁。"""
        self._session = requests.Session()
        results: List[Dict[str, Any]] = []
        try:
            cookie = (self._cookie or self.__get_site_cookie() or "").strip()
            if not cookie or "c_secure_pass=" not in cookie:
                self.__finish_run({"status": "auth_failed", "message": "缺少有效 Cookie"}, results)
                return
            limit = 200 if self._until_pills_exhausted else self._max_runs
            for run_index in range(limit):
                if self._stop_event.is_set():
                    break
                logger.info(f"思齐重启人生第{run_index + 1}/{limit}局开始：策略={'/'.join(self._strategies)}")
                result = self.__run_one(cookie)
                results.append(result)
                logger.info(self.__run_result_log(run_index + 1, result))
                if result.get("auth_failed") or result.get("uncertain") or result.get("error"):
                    break
                pills = result.get("pills")
                if pills is None:
                    break
                if pills is not None and pills <= self._reserve_pills:
                    break
            self.__finish_run({"status": "completed", "message": self.__batch_message(results)}, results)
        except Exception as exc:
            logger.exception("思齐重启人生后台任务异常")
            try:
                self.__finish_run({"status": "error", "message": f"任务异常：{exc.__class__.__name__}"}, results)
            except Exception:
                logger.exception("记录思齐重启人生异常结果失败")
        finally:
            if self._session is not None:
                self._session.close()
            self._session = None
            self._lock.release()

    def run(self, scheduled: bool = False) -> Dict[str, Any]:
        if not self._lock.acquire(blocking=False):
            return {"status": "running", "message": "已有任务正在执行"}
        self._stop_event.clear()
        self._session = requests.Session()
        results: List[Dict[str, Any]] = []
        try:
            cookie = (self._cookie or self.__get_site_cookie() or "").strip()
            if not cookie or "c_secure_pass=" not in cookie:
                return self.__finish_run({"status": "auth_failed", "message": "缺少有效 Cookie"}, results)
            limit = 200 if self._until_pills_exhausted else self._max_runs
            for run_index in range(limit):
                if self._stop_event.is_set():
                    break
                logger.info(f"思齐重启人生第{run_index + 1}/{limit}局开始：策略={'/'.join(self._strategies)}")
                result = self.__run_one(cookie)
                results.append(result)
                logger.info(self.__run_result_log(run_index + 1, result))
                if result.get("auth_failed") or result.get("uncertain") or result.get("error"):
                    break
                pills = result.get("pills")
                if pills is None:
                    break
                if pills is not None and pills <= self._reserve_pills:
                    break
            message = self.__batch_message(results)
            return self.__finish_run({"status": "completed", "message": message}, results)
        except Exception as exc:
            logger.exception("思齐重启人生任务异常")
            try:
                return self.__finish_run({"status": "error", "message": f"任务异常：{exc.__class__.__name__}"}, results)
            except Exception:
                logger.exception("记录思齐重启人生异常结果失败")
                return {"status": "error", "message": f"任务异常：{exc.__class__.__name__}",
                        "data": {"results": results, "profit": 0}}
        finally:
            if self._session is not None:
                self._session.close()
            self._session = None
            self._lock.release()

    def save_config_api(self, config: MowanLifeConfig) -> Dict[str, Any]:
        values = MowanLifeConfig.model_validate(config).model_dump()
        with self._schedule_lock:
            if self._lock.locked():
                return {"success": False, "message": "任务执行中，请结束后再保存配置", "config": self.get_config_api()}
            run_once = values.pop("run_once", False)
            values["stats"] = self._stats
            self.update_config(values)
            self.init_plugin(values)
            if run_once:
                self.__queue_run()
        return {"success": True, "message": "配置已保存" + ("，任务已启动" if run_once else ""),
                "config": self.get_config_api()}

    def get_config_api(self) -> Dict[str, Any]:
        return {
            "enabled": self._enabled, "notify": self._notify, "run_once": False,
            "cron": self._cron, "max_runs": self._max_runs,
            "until_pills_exhausted": self._until_pills_exhausted,
            "reserve_pills": self._reserve_pills,
            **{f"stage{index}": self._strategies[index - 1] for index in range(1, 6)},
            "cookie": self._cookie,
        }

    def get_stats_api(self) -> Dict[str, Any]:
        stats = dict(self._stats)
        stats["history"] = list(stats.get("history", []))[-20:]
        return {"success": True, "data": {"stats": stats, "display": {
            "enabled": self._enabled, "running": self._lock.locked(),
            "version": self.plugin_version, "timezone": settings.TZ,
            "strategies": list(self._strategies), "max_runs": self._max_runs,
            "until_pills_exhausted": self._until_pills_exhausted,
            "reserve_pills": self._reserve_pills,
        }}}

    @eventmanager.register(EventType.PluginAction)
    def run_command(self, event: Event = None):
        data = event.event_data if event else {}
        if not isinstance(data, dict) or data.get("action") != "siqi_mowanlife":
            return
        launched = bool(self.__queue_run())
        self.post_message(channel=data.get("channel"), userid=data.get("user"),
                          mtype=NotificationType.Plugin, title="【思齐魔丸重启人生】",
                          text="任务已启动，完成后会发送通知。" if launched else "已有任务正在执行。")

    def __run_one(self, cookie: str) -> Dict[str, Any]:
        page = self.__fetch_page(cookie)
        if page.get("auth_failed"):
            return page
        state = page.get("resume")
        if state:
            run_id = str(state.get("run_id") or "")
            if not run_id:
                return {"error": True, "message": "发现未完成人生但缺少 run_id，已停止"}
            resumed = True
        else:
            if page.get("pills") is None:
                return {"error": True, "message": "无法读取当前魔丸数量，已停止以避免超额消耗"}
            if page.get("pills") is not None and page["pills"] <= self._reserve_pills:
                return {"success": True, "skipped": True, "pills": page["pills"], "message": "魔丸已达到保留数量"}
            start = self.__post_action(cookie, {"action": "start_run"})
            if not start.get("success"):
                return start
            state = start.get("state") or {}
            run_id = str(start.get("run_id") or state.get("run_id") or "")
            resumed = False
            if not run_id:
                return {"error": True, "message": "开始人生响应缺少 run_id，已停止"}
        events: List[Dict[str, Any]] = []
        while True:
            round_no = self.__safe_int(state.get("round"), 1, 1)
            max_rounds = self.__safe_int(state.get("maxRounds", state.get("max_rounds")), 5, 1)
            happiness = self.__safe_int(state.get("happiness"), 0, -1000000)
            if happiness < self.__safe_int(state.get("min_happiness"), 400, 0):
                return {"success": True, "ended": True, "profit": 0, "pills": state.get("magicPills"),
                        "round": round_no, "events": events, "message": "幸福值过低，人生提前结束", "resumed": resumed}
            if round_no > max_rounds:
                return {"success": True, "ended": True, "profit": state.get("final_profit", 0),
                        "pills": state.get("magicPills"), "round": round_no, "events": events,
                        "message": "人生已完成", "resumed": resumed}
            choice = self.__choice_for_round(round_no)
            response = self.__post_action(cookie, {"action": "choose", "run_id": run_id, "choice": choice})
            if response.get("timeout") or response.get("network_error"):
                reconciled = self.__fetch_page(cookie)
                resume = reconciled.get("resume")
                if resume and str(resume.get("run_id")) == run_id and self.__safe_int(resume.get("round"), round_no, 1) > round_no:
                    state = resume
                    resumed = True
                    continue
                return {"uncertain": True, "message": "选择回执不确定，已停止避免重复消耗", "run_id": run_id,
                        "events": events, "pills": reconciled.get("pills")}
            if not response.get("success"):
                response["run_id"] = run_id
                response["events"] = events
                return response
            event = response.get("event")
            if isinstance(event, dict):
                events.append({"stage": event.get("stage", round_no), "name": str(event.get("name", ""))[:120],
                               "happiness": event.get("happiness"), "wealth": event.get("wealth"),
                               "choice": choice})
            state = response.get("state") or state
            if response.get("ended"):
                return {"success": True, "ended": True, "profit": response.get("state", {}).get("final_profit", 0),
                        "pills": response.get("state", {}).get("magicPills"),
                        "round": state.get("round"), "events": events,
                        "ended_reason": response.get("ended_reason"), "message": "人生已结算", "resumed": resumed}

    def __fetch_page(self, cookie: str) -> Dict[str, Any]:
        started = time.monotonic()
        logger.info("思齐重启人生读取页面开始")
        try:
            response = self._session.get(self.LIFE_URL, headers={"accept": "text/html,application/xhtml+xml",
                                                                  "user-agent": self._user_agent},
                                         cookies=self.__cookie_to_dict(cookie), timeout=(10, 30),
                                         verify=True, allow_redirects=False)
            if response.status_code in {401, 403} or "login" in response.headers.get("Location", "").lower():
                result = {"auth_failed": True, "message": "Cookie失效或访问被拒绝"}
                logger.warning(f"思齐重启人生读取页面结束：HTTP {response.status_code}，结果=认证失败，耗时{time.monotonic() - started:.2f}秒")
                return result
            if response.status_code != 200:
                result = {"error": True, "message": f"重启人生页面 HTTP {response.status_code}"}
                logger.warning(f"思齐重启人生读取页面结束：HTTP {response.status_code}，结果=失败，耗时{time.monotonic() - started:.2f}秒")
                return result
            soup = BeautifulSoup(response.text, "html.parser")
            pills = self.__text_int(soup.select_one("#pills"))
            resume = self.__parse_resume(response.text)
            logger.info(f"思齐重启人生读取页面结束：HTTP 200，魔丸={pills if pills is not None else '未知'}，未完成人生={'是' if resume else '否'}，耗时{time.monotonic() - started:.2f}秒")
            return {"success": True, "pills": pills, "resume": resume}
        except requests.Timeout:
            logger.warning(f"思齐重启人生读取页面超时：耗时{time.monotonic() - started:.2f}秒")
            return {"timeout": True, "message": "读取重启人生页面超时"}
        except requests.RequestException as exc:
            logger.warning(f"思齐重启人生读取页面失败：类型={exc.__class__.__name__}，耗时{time.monotonic() - started:.2f}秒")
            return {"network_error": True, "message": "读取重启人生页面失败"}

    def __post_action(self, cookie: str, data: Dict[str, Any]) -> Dict[str, Any]:
        action = str(data.get("action", ""))
        started = time.monotonic()
        detail = []
        if data.get("choice") in {"roll", "rest"}:
            detail.append(f"选择={'内卷' if data['choice'] == 'roll' else '躺平'}")
        if data.get("run_id"):
            detail.append(f"run_id={str(data['run_id'])[:40]}")
        suffix = f"，{'，'.join(detail)}" if detail else ""
        logger.info(f"思齐重启人生请求开始：action={action}{suffix}")
        try:
            response = self._session.post(self.LIFE_URL, headers={"content-type": "application/x-www-form-urlencoded",
                                                                   "user-agent": self._user_agent, "accept": "application/json",
                                                                   "origin": self.BASE_URL, "referer": self.LIFE_URL},
                                          cookies=self.__cookie_to_dict(cookie), data=data, timeout=(10, 30),
                                          verify=True, allow_redirects=False)
            if response.status_code in {401, 403} or "login" in response.headers.get("Location", "").lower():
                logger.warning(f"思齐重启人生请求结束：action={action}，HTTP {response.status_code}，结果=认证失败，耗时{time.monotonic() - started:.2f}秒")
                return {"success": False, "auth_failed": True, "message": "Cookie失效或访问被拒绝"}
            if response.status_code != 200:
                logger.warning(f"思齐重启人生请求结束：action={action}，HTTP {response.status_code}，结果=HTTP失败，耗时{time.monotonic() - started:.2f}秒")
                return {"success": False, "message": f"HTTP {response.status_code}"}
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("success"), bool):
                logger.warning(f"思齐重启人生请求结束：action={action}，HTTP 200，结果=响应格式异常，耗时{time.monotonic() - started:.2f}秒")
                return {"success": False, "message": "响应缺少布尔 success 字段"}
            state = payload.get("state") if isinstance(payload.get("state"), dict) else {}
            event = payload.get("event") if isinstance(payload.get("event"), dict) else {}
            result_detail = [f"success={payload.get('success')}"]
            if event:
                result_detail.append(f"事件={str(event.get('name', '未知'))[:80]}")
                result_detail.append(f"幸福变化={event.get('happiness', '未知')}")
                result_detail.append(f"财富变化={event.get('wealth', '未知')}")
            for key, label in (("round", "阶段"), ("happiness", "幸福"), ("wealth", "财富"),
                               ("magicPills", "魔丸"), ("final_profit", "收益")):
                if key in state:
                    result_detail.append(f"{label}={state[key]}")
            if payload.get("ended"):
                result_detail.append(f"结局={payload.get('ended_reason') or '完成'}")
            logger.info(f"思齐重启人生请求结束：action={action}，HTTP 200，{'，'.join(result_detail)}，耗时{time.monotonic() - started:.2f}秒")
            return payload
        except requests.Timeout:
            logger.warning(f"思齐重启人生请求超时：action={action}，耗时{time.monotonic() - started:.2f}秒")
            return {"success": False, "timeout": True, "message": "请求超时，结果待核对"}
        except (requests.RequestException, ValueError) as exc:
            logger.warning(f"思齐重启人生请求失败：action={action}，类型={exc.__class__.__name__}，耗时{time.monotonic() - started:.2f}秒")
            return {"success": False, "network_error": True, "message": f"请求失败：{exc.__class__.__name__}"}

    def __finish_run(self, summary: Dict[str, Any], results: List[Dict[str, Any]]) -> Dict[str, Any]:
        now = time.time()
        finished = [item for item in results if item.get("success") and not item.get("skipped")]
        profit = sum(self.__safe_int(item.get("profit"), 0, -100000000) for item in finished)
        history = self._stats.get("history")
        if not isinstance(history, list):
            history = []
            self._stats["history"] = history
        for item in finished:
            self._stats["total_runs"] = self.__safe_int(self._stats.get("total_runs"), 0, 0) + 1
            self._stats["total_profit"] = self.__safe_int(self._stats.get("total_profit"), 0, 0) + self.__safe_int(item.get("profit"), 0, -100000000)
            history.append({"time": now, "profit": item.get("profit", 0), "pills": item.get("pills"),
                                            "message": item.get("message", ""), "ended_reason": item.get("ended_reason"),
                                            "events": item.get("events", [])})
        if results:
            last = results[-1]
            if last.get("pills") is not None:
                self._stats["last_pills"] = last.get("pills")
        self._stats["last_result"] = summary.get("message", "任务结束")
        self._stats["uncertain"] = any(item.get("uncertain") for item in results)
        self._stats["last_run"] = now
        logger.info(f"思齐重启人生任务结束：{summary.get('message', '任务结束')}，本批次收益={profit}，记录局数={len(finished)}，最后魔丸={self._stats.get('last_pills', '未知')}")
        self.__persist()
        result = {**summary, "data": {"results": results, "profit": profit}}
        if self._notify:
            try:
                self.post_message(mtype=NotificationType.Plugin, title="【思齐魔丸重启人生】",
                                  text=summary.get("message", "任务结束"))
            except Exception:
                logger.exception("发送思齐魔丸重启人生通知失败")
        return result

    def __batch_message(self, results: List[Dict[str, Any]]) -> str:
        if not results:
            return "未执行重启人生"
        if any(item.get("uncertain") for item in results):
            return "选择回执不确定，已停止后续运行，请打开网页核对未完成人生"
        if all(item.get("skipped") for item in results):
            return results[-1].get("message", "魔丸不足")
        completed = sum(1 for item in results if item.get("success") and not item.get("skipped"))
        profit = sum(self.__safe_int(item.get("profit"), 0, -100000000) for item in results)
        return f"已运行{completed}次人生，累计收益{profit}魔力"

    @staticmethod
    def __run_result_log(run_index: int, result: Dict[str, Any]) -> str:
        events = result.get("events") if isinstance(result.get("events"), list) else []
        trail = "；".join(
            f"第{event.get('stage', '?')}阶段{('内卷' if event.get('choice') == 'roll' else '躺平')}"
            f"·{str(event.get('name', '未知'))[:60]}"
            f"（幸福{event.get('happiness', '未知')}，财富{event.get('wealth', '未知')}）"
            for event in events if isinstance(event, dict)
        ) or "无事件详情"
        return (f"思齐重启人生第{run_index}局结束：结果={result.get('message', '未知')}，"
                f"收益={result.get('profit', 0)}，魔丸={result.get('pills', '未知')}，事件轨迹={trail}")

    def __choice_for_round(self, round_no: int) -> str:
        strategy = self._strategies[max(0, min(4, round_no - 1))]
        return random.choice(("roll", "rest")) if strategy == "random" else strategy

    @staticmethod
    def __valid_strategy(value: Any) -> str:
        return value if value in {"random", "roll", "rest"} else "random"

    @staticmethod
    def __safe_int(value: Any, default: int, minimum: int) -> int:
        try:
            value = int(value)
        except (TypeError, ValueError, OverflowError):
            value = default
        return max(value, minimum)

    @staticmethod
    def __text_int(node) -> Optional[int]:
        if node is None:
            return None
        found = re.search(r"-?\d[\d,]*", node.get_text(" ", strip=True))
        return int(found.group(0).replace(",", "")) if found else None

    @staticmethod
    def __parse_resume(html: str) -> Optional[Dict[str, Any]]:
        for script in BeautifulSoup(html, "html.parser").find_all("script"):
            text = script.get_text()
            marker = re.search(r"const\s+resumePayload\s*=\s*", text)
            if not marker:
                continue
            raw = text[marker.end():].lstrip()
            if raw.startswith("null"):
                return None
            if raw.startswith("{"):
                try:
                    value, _ = json.JSONDecoder().raw_decode(raw)
                    return value if isinstance(value, dict) else None
                except json.JSONDecodeError:
                    return None
        return None

    def __get_site_cookie(self) -> str:
        try:
            site = SiteOper().get_by_domain(self.SITE_DOMAIN)
            ua = getattr(site, "ua", None) if site else None
            self._user_agent = ua.strip() if isinstance(ua, str) and ua.strip() else self.USER_AGENT
            return str(getattr(site, "cookie", "") or "") if site else ""
        except Exception:
            self._user_agent = self.USER_AGENT
            return ""

    @staticmethod
    def __cookie_to_dict(cookie: str) -> Dict[str, str]:
        if any(char in cookie for char in "\r\n"):
            raise ValueError("Cookie 包含非法换行符")
        result = {}
        for item in cookie.split(";"):
            if "=" not in item:
                continue
            key, value = item.split("=", 1)
            if key.strip():
                result[key.strip()] = value.strip()
        return result

    def __safe_stats(self, value: Dict[str, Any]) -> Dict[str, Any]:
        history = value.get("history") if isinstance(value.get("history"), list) else []
        return {"history": history[-20:], "last_result": str(value.get("last_result", "尚未执行")),
                "last_pills": value.get("last_pills"), "total_runs": self.__safe_int(value.get("total_runs"), 0, 0),
                "total_profit": self.__safe_int(value.get("total_profit"), 0, 0),
                "uncertain": bool(value.get("uncertain", False)), "last_run": value.get("last_run")}

    def __persist(self):
        values = {**self.get_config_api(), "run_once": False, "stats": self._stats}
        try:
            self.update_config(values)
        except Exception:
            logger.error("保存思齐魔丸重启人生状态失败")
