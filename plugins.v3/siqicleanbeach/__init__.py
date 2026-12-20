"""思齐自动收垃圾（MoviePilot V3 移植版）。

原作者 bfjy，源码来自 bfjy2024/MoviePilot-Plugins，按原仓库 GPL-3.0
许可改造。V3 适配由 xchenya 维护；搬砖已获用户宿主日志验证，新调度未经真实联调。
"""
import math
import re
import threading
import time
from typing import Any, Dict, List, Literal, Optional, Tuple
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field, field_validator
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.schedulers.background import BackgroundScheduler


from app.sdk.events import Event, eventmanager
from app.core.config import settings
from app.db.oper.site import SiteOper
from app.sdk.logging import logger
from app.sdk.scheduler import update_plugin_job
from app.plugins import _PluginBase
from app.schemas.types import EventType, NotificationType


class ActionResponse(BaseModel):
    success: bool
    message: str = ""


class StatsResponse(BaseModel):
    success: bool
    data: Dict[str, Any] = Field(default_factory=dict)


class ExchangeRequest(BaseModel):
    quantity: int = Field(default=1, ge=1, le=100)


class CleanBeachConfig(BaseModel):
    """公开配置只接受设置字段，禁止客户端写入运行缓存。"""
    model_config = ConfigDict(extra="forbid", strict=True)

    enabled: bool = False
    notify: bool = True
    auto_brick: bool = False
    auto_craft: bool = False
    craft_quantity: int = Field(default=25, ge=1, le=25)
    craft_until_exhausted: bool = False
    auto_exchange: bool = False
    exchange_quantity: int = Field(default=100, ge=1, le=100)
    exchange_cron: str = "0 9 * * *"
    cookie: str = ""
    schedule_mode: Literal["auto", "cron", "interval"] = "auto"
    cron: str = "1 */2 * * *"
    interval_minutes: int = Field(default=121, ge=1)
    brick_cron: str = ""
    brick_retry_limit: int = Field(default=1, ge=0, le=10)
    run_once: bool = False

    @field_validator("cron", "brick_cron", "exchange_cron")
    @classmethod
    def validate_cron(cls, value, info):
        value = value.strip()
        if value:
            CronTrigger.from_crontab(value)
        elif info.field_name in {"cron", "exchange_cron"}:
            raise ValueError("Cron 不能为空")
        return value


class ConfigResponse(ActionResponse):
    config: Optional[CleanBeachConfig] = None


class SiQiCleanBeach(_PluginBase):
    plugin_name = "思齐自动收垃圾"
    plugin_desc = "自动清理沙滩、每日搬砖、魔丸炼造和定时出售，支持站点冷却、Cron与手动操作。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/Moviepilot_A.png"
    plugin_version = "2.7.0"
    plugin_author = "xchenya"
    author_url = "https://github.com/xchenya"
    plugin_config_prefix = "siqicleanbeach_"
    plugin_order = 30
    auth_level = 2

    SITE_DOMAIN = "si-qi.xyz"
    BASE_URL = "https://si-qi.xyz"
    MOWAN_URL = f"{BASE_URL}/mowan.php"
    USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36 Edg/148.0.0.0"

    _enabled = False
    _cookie = ""
    _schedule_mode = "interval"
    _cron = "1 */2 * * *"
    _interval_minutes = 121
    _notify = True
    _run_once = False

    ITEM_ICONS = {
        "砖块": "🧱",
        "木材": "🪵",
        "塑料袋": "🛍️",
        "瓶子": "🧴",
        "螺丝": "🔩",
        "旧电池": "🔋",
        "破铜片": "🪙",
        "木工件": "🪚",
        "塑料件": "🪣",
        "简易工具": "🛠️",
        "能量碎片": "⚡",
        "魔丸胚胎": "🥚",
        "魔丸": "⚗️",
        "蚯蚓": "🪱"
    }

    ITEM_COLORS = {
        "砖块": "#a0522d",
        "木材": "#f39c12",
        "塑料袋": "#3498db",
        "瓶子": "#1abc9c",
        "螺丝": "#95a5a6",
        "旧电池": "#2c3e50",
        "破铜片": "#e67e22",
        "木工件": "#d4a574",
        "塑料件": "#5dade2",
        "简易工具": "#7f8c8d",
        "能量碎片": "#f1c40f",
        "魔丸胚胎": "#d7bde2",
        "魔丸": "#8e44ad",
        "蚯蚓": "#e67e22"
    }

    CRAFT_RECIPES = {
        1: {"name": "木工件", "requires": {"砖块": 5, "木材": 1, "塑料袋": 1}},
        2: {"name": "塑料件", "requires": {"砖块": 5, "塑料袋": 1, "瓶子": 1}},
        3: {"name": "简易工具", "requires": {"螺丝": 2, "木工件": 2}},
        4: {"name": "能量碎片", "requires": {"旧电池": 1, "塑料件": 2}},
        5: {"name": "魔丸胚胎", "requires": {"破铜片": 1, "简易工具": 1, "能量碎片": 1}},
        6: {"name": "魔丸", "requires": {"砖块": 10, "魔丸胚胎": 2}},
    }
    CRAFT_MAX_BATCH = {1: 100, 2: 100, 3: 100, 4: 1, 5: 100, 6: 25}

    def __init__(self):
        super().__init__()
        # V3 支持插件分身；可变数据和运行锁均属于当前实例。
        self._lock = threading.Lock()
        self._schedule_lock = threading.RLock()
        self._scheduler = None
        self._next_run_at = None
        self._schedule_generation = 0
        self._auth_blocked = False
        self._stop_event = threading.Event()
        self._stopped = False
        self._session = None
        self._inventory_auth_failed = False
        self._enabled = False
        self._cookie = ""
        self._user_agent = self.USER_AGENT
        self._schedule_mode = "interval"
        self._cron = "1 */2 * * *"
        self._interval_minutes = 121
        self._auto_brick = False
        self._auto_craft = False
        self._craft_quantity = 25
        self._craft_until_exhausted = False
        self._auto_exchange = False
        self._exchange_quantity = 100
        self._exchange_cron = "0 9 * * *"
        self._brick_cron = ""
        self._brick_cron_error = ""
        self._brick_retry_limit = 1
        self._notify = True
        self._run_once = False
        self._inventory: Dict[str, Dict[str, Any]] = {}
        self._stats: Dict[str, Any] = {
            "last_update": None,
            "last_result": "",
            "total_items_count": 0,
            "history": [],
        }

    def _queue_manual_run(self) -> bool:
        """预先占用运行锁，防止多个请求同时被报告为已启动。"""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            self._stop_event.clear()
            threading.Thread(target=self.run_clean_task, kwargs={"reserved": True}, daemon=True).start()
        except Exception:
            self._lock.release()
            raise
        return True

    def init_plugin(self, config: dict = None, *, _config_lock_held: bool = False):
        config = config or {}
        running = self._lock.locked() and not _config_lock_held
        self.stop_service()
        self._auth_blocked = False
        site_cookie = self.__get_site_cookie()

        self._enabled = bool(config.get("enabled", False))
        self._cookie = (config.get("cookie") or site_cookie or "").strip()
        self._schedule_mode = config.get("schedule_mode", "interval" if config else "auto")
        if self._schedule_mode not in {"auto", "cron", "interval"}:
            self._schedule_mode = "interval"
        self._cron = (config.get("cron") or "1 */2 * * *").strip()
        self._interval_minutes = self.__safe_int(config.get("interval_minutes"), 121, min_value=1)
        self._auto_brick = bool(config.get("auto_brick", False))
        self._auto_craft = bool(config.get("auto_craft", False))
        self._craft_quantity = min(25, self.__safe_int(config.get("craft_quantity"), 25, min_value=1))
        self._craft_until_exhausted = bool(config.get("craft_until_exhausted", False))
        self._auto_exchange = bool(config.get("auto_exchange", False))
        self._exchange_quantity = min(100, self.__safe_int(config.get("exchange_quantity"), 100, min_value=1))
        self._exchange_cron = str(config.get("exchange_cron") or "0 9 * * *").strip()
        try:
            CronTrigger.from_crontab(self._exchange_cron)
        except (TypeError, ValueError):
            self._exchange_cron = "0 9 * * *"
        self._brick_cron = str(config.get("brick_cron") or "").strip()
        self._brick_cron_error = ""
        self._brick_retry_limit = min(10, self.__safe_int(config.get("brick_retry_limit"), 1, min_value=0))
        self._notify = bool(config.get("notify", True))
        self._run_once = bool(config.get("run_once", False))

        stats = config.get("stats", {})
        if stats and not running:
            self._stats.update(stats)
        
        inventory = config.get("inventory", {})
        if inventory and not running:
            self._inventory = inventory

        if self._schedule_mode == "auto" and self._stats.get("due_schedule_version") != 1:
            # 旧版本的下次检查时间可能带121/1440分钟限制，升级后先只读同步。
            self._stats.pop("beach_due_at", None)
            self._stats.pop("brick_due_at", None)
            self._stats["due_schedule_version"] = 1
        if self._stats.get("brick_retry_policy") != 1:
            self._stats["brick_retry_count"] = 0
            self._stats["brick_retry_policy"] = 1
        if (self._stats.get("brick_schedule_cron", "") != self._brick_cron
                or self._brick_cron and self._stats.get("brick_schedule_timezone", settings.TZ) != settings.TZ):
            self._stats.pop("brick_due_at", None)
            self._stats["brick_retry_count"] = 0
        self._stats["brick_schedule_cron"] = self._brick_cron
        self._stats["brick_schedule_timezone"] = settings.TZ
        if self._brick_cron:
            next_brick = self.__next_brick_time(time.time())
            if not self.__valid_due(self._stats.get("brick_due_at")) or next_brick is None:
                self._stats["brick_due_at"] = next_brick
        if self.__safe_int(self._stats.get("brick_retry_count"), 0) > self._brick_retry_limit:
            self._stats["brick_retry_count"] = 0
            self._stats["brick_due_at"] = self.__next_brick_time(time.time())
        if not running and not self._stats.get("brick_success"):
            for record in reversed(self._stats.get("history", [])):
                if isinstance(record, dict) and self.__record_brick_success(record.get("brick", {})):
                    break
        self._stopped = False

        logger.info(
            f"思齐自动收垃圾插件初始化完成：enabled={self._enabled}, "
            f"schedule_mode={self._schedule_mode}, interval_minutes={self._interval_minutes}"
        )
        if not running:
            self._stop_event.clear()

        if self._run_once:
            self._run_once = False
            self.update_config({
                "enabled": self._enabled,
                "auto_brick": self._auto_brick,
                "auto_craft": self._auto_craft,
                "craft_quantity": self._craft_quantity,
                "craft_until_exhausted": self._craft_until_exhausted,
                "auto_exchange": self._auto_exchange,
                "exchange_quantity": self._exchange_quantity,
                "exchange_cron": self._exchange_cron,
                "brick_cron": self._brick_cron,
                "brick_retry_limit": self._brick_retry_limit,
                "cookie": self._cookie,
                "schedule_mode": self._schedule_mode,
                "cron": self._cron,
                "interval_minutes": self._interval_minutes,
                "notify": self._notify,
                "run_once": False,
                "stats": self._stats,
                "inventory": self._inventory
            })
            logger.info("收到配置页立即运行请求，后台启动收垃圾任务")
            if not self._queue_manual_run():
                logger.warning("已有思齐清理任务正在执行，本次立即运行请求已跳过")
        self.__schedule_next()

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return [
            {
                "cmd": "/siqi_clean_beach",
                "event": EventType.PluginAction,
                "desc": "立即清理思齐沙滩",
                "category": "站点",
                "data": {
                    "action": "siqi_clean_beach"
                }
            }
        ]

    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/run",
                "endpoint": self.run_once_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "立即清理思齐沙滩",
                "description": "按当前插件配置立即执行一次清理沙滩任务。",
                "response_model": ActionResponse
            },
            {
                "path": "/craft",
                "endpoint": self.run_craft_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "立即炼造魔丸",
                "description": "只刷新库存并按炼造设置执行魔丸炼造，不触发沙滩清理或搬砖。",
                "response_model": ActionResponse
            },
            {
                "path": "/exchange",
                "endpoint": self.run_exchange_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "立即出售魔丸",
                "description": "按指定数量出售魔丸，单次最多100颗，并在写入前后核对库存。",
                "response_model": ActionResponse
            },
            {
                "path": "/stats",
                "endpoint": self.get_stats_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取收垃圾统计数据",
                "description": "获取思齐收垃圾的统计数据。",
                "response_model": StatsResponse
            },
            {"path": "/config", "endpoint": self.get_config_api, "methods": ["GET"],
             "auth": "bear", "summary": "获取思齐清理设置", "response_model": Dict[str, Any]},
            {"path": "/config", "endpoint": self.save_config_api, "methods": ["POST"],
             "auth": "bear", "summary": "保存思齐清理设置", "response_model": ConfigResponse},
            # 旧版已包含插件名前缀；保留已有地址，Vue 使用上方相对路径。
            {"path": "/SiQiCleanBeach/run", "endpoint": self.run_once_api, "methods": ["POST"],
             "auth": "bear", "summary": "兼容旧版立即运行地址", "response_model": ActionResponse},
            {"path": "/SiQiCleanBeach/stats", "endpoint": self.get_stats_api, "methods": ["GET"],
             "auth": "bear", "summary": "兼容旧版统计地址", "response_model": StatsResponse},
        ]

    def get_service(self) -> List[Dict[str, Any]]:
        if not self._enabled:
            return []

        services = []
        if self._auto_exchange:
            try:
                exchange_trigger = CronTrigger.from_crontab(
                    self._exchange_cron, timezone=ZoneInfo(settings.TZ)
                )
                services.append({
                    "id": "SiQiCleanBeach.Exchange",
                    "name": "思齐定时卖魔丸",
                    "trigger": exchange_trigger,
                    "func": self.run_exchange_task,
                    "kwargs": {"scheduled": True},
                })
            except (TypeError, ValueError):
                logger.warning(f"卖魔丸 Cron 无效：{self._exchange_cron}")

        if self._schedule_mode == "auto":
            return services  # 自动模式自行安排一次性清理任务，卖魔丸仍使用独立 Cron。

        if self._schedule_mode == "interval":
            try:
                trigger = IntervalTrigger(minutes=self._interval_minutes)
                logger.info(f"使用间隔触发器：每{self._interval_minutes}分钟执行一次")
                services.append({
                    "id": "SiQiCleanBeach",
                    "name": "思齐自动收垃圾",
                    "trigger": trigger,
                    "func": self.run_clean_task,
                    "kwargs": {"scheduled": True}
                })
                return services
            except Exception as e:
                logger.warning(f"间隔触发器创建失败：{e}")
                return []
        else:
            if not self._cron:
                return []
            try:
                trigger = CronTrigger.from_crontab(self._cron)
                logger.info(f"使用Cron触发器：{self._cron}")
                services.append({
                    "id": "SiQiCleanBeach",
                    "name": "思齐自动收垃圾",
                    "trigger": trigger,
                    "func": self.run_clean_task,
                    "kwargs": {"scheduled": True}
                })
                return services
            except ValueError as e:
                logger.warning(f"Cron配置无效：{e}")
                return []

    def get_render_mode(self) -> Tuple[str, str]:
        return "vue", f"dist/assets-v{self.plugin_version}"

    def get_form(self) -> Tuple[None, Dict[str, Any]]:
        return None, self.get_config_api()

    def get_page(self) -> List[dict]:
        return []

    def stop_service(self):
        # 已发出的请求不能撤回；阻断当前任务后续请求。
        with self._schedule_lock:
            self._stop_event.set()
            self._stopped = True
            self._schedule_generation += 1
            if self._scheduler is not None:
                self._scheduler.shutdown(wait=False)
                self._scheduler = None
            self._next_run_at = None
        logger.info("思齐自动收垃圾插件停止，已取消本地到期任务")

    def __schedule_next(self, not_before: float = 0):
        with self._schedule_lock:
            if not self._enabled or self._stopped or self._auth_blocked:
                return
            now = time.time()
            keys = ["beach_due_at"] if self._schedule_mode == "auto" else []
            if (self._auto_brick and not self._brick_cron_error
                    and (self._schedule_mode == "auto" or self._brick_cron or self._stats.get("brick_retry_count"))):
                keys.append("brick_due_at")
            if not keys:
                return
            dates = [self._stats.get(key) for key in keys]
            due = min(value if self.__valid_due(value) else now + 15 for value in dates)
            if self._scheduler is None:
                self._scheduler = BackgroundScheduler()
                self._scheduler.start()
            self._next_run_at = max(now + 15, not_before, due)
            self._scheduler.add_job(
                self.__run_due_job, trigger="date", id="siqi_due", replace_existing=True,
                run_date=datetime.fromtimestamp(self._next_run_at, timezone.utc),
                args=[self._schedule_generation], misfire_grace_time=None, max_instances=1,
            )

    def __run_due_job(self, generation: int):
        result = self.run_clean_task(scheduled=True, generation=generation, brick_only=self._schedule_mode != "auto")
        if result["status"] in {"running", "waiting"}:
            self.__schedule_next(not_before=time.time() + 30)

    def __retry_due(self, action: str) -> float:
        key = f"{action}_retry_count"
        count = min(self.__safe_int(self._stats.get(key), 0, min_value=0) + 1, 4)
        self._stats[key] = count
        return time.time() + (300, 900, 1800, 3600)[count - 1]

    def __next_brick_time(self, after: float) -> Optional[float]:
        try:
            zone = settings.TZ if self._brick_cron else "Asia/Shanghai"
            trigger = CronTrigger.from_crontab(self._brick_cron or "0 0 * * *", timezone=zone)
            instant = datetime.fromtimestamp(after, timezone.utc)
            next_time = trigger.get_next_fire_time(instant, instant)
            if next_time is not None:
                return next_time.timestamp() + (0 if self._brick_cron else 15)
        except (ValueError, TypeError, KeyError):
            pass
        self._brick_cron_error = "搬砖 Cron 无效，请检查5段表达式和宿主时区"
        logger.warning(self._brick_cron_error)
        return None

    def __plan_brick(self, brick: dict):
        now = time.time()
        reset_at = self._stats.get("brick_day_reset_at")
        if (self.__valid_brick_state({**brick, "bricks_moved": brick.get("bricks_moved", 0)})
                and self.__valid_due(brick.get("_received_at"))):
            reset_at = brick["_received_at"] + brick["next_brick_reset_ts"] - brick["server_now"]
            self._stats["brick_day_reset_at"] = reset_at
        regular = self.__next_brick_time(now) if self._brick_cron or not self.__valid_due(reset_at) or reset_at <= now else reset_at + 15
        retries = self.__safe_int(self._stats.get("brick_retry_count"), 0, min_value=0)
        if (not brick.get("success") and not brick.get("auth_failed") and not brick.get("cancelled")
                and (not self.__valid_brick_state({**brick, "bricks_moved": brick.get("bricks_moved", 0)})
                     or self.__safe_int(brick.get("daily_bricks"), 0, min_value=0) < 50)
                and retries < self._brick_retry_limit):
            retry_at = now + (300, 900, 1800, 3600)[min(retries, 3)]
            if regular is not None and retry_at < regular:
                self._stats["brick_retry_count"] = retries + 1
                self._stats["brick_due_at"] = retry_at
                return
        self._stats["brick_retry_count"] = 0
        self._stats["brick_due_at"] = regular

    def __record_brick_success(self, brick: dict) -> bool:
        if (not isinstance(brick, dict) or brick.get("success") is not True
                or not self.__valid_brick_state(brick) or brick.get("bricks_moved", 0) <= 0
                or not self.__valid_due(brick.get("_received_at"))):
            return False
        self._stats["brick_success"] = {
            "at": brick["_received_at"], "moved": brick["bricks_moved"], "daily": brick["daily_bricks"],
            "reset_at": brick["_received_at"] + brick["next_brick_reset_ts"] - brick["server_now"],
        }
        return True

    def __brick_today_result(self) -> str:
        success = self._stats.get("brick_success")
        now = time.time()
        if (isinstance(success, dict) and self.__valid_due(success.get("at"))
                and self.__valid_due(success.get("reset_at")) and success["at"] <= now < success["reset_at"]):
            when = datetime.fromtimestamp(success["at"], ZoneInfo(settings.TZ)).strftime("%Y-%m-%d %H:%M")
            return f"{when} 搬砖成功，本次{success.get('moved', '未知')}块，今日{success.get('daily', '未知')}/50"
        reset_at = self._stats.get("brick_day_reset_at")
        if self._stats.get("daily_bricks") == 50 and self.__valid_due(reset_at) and now < reset_at:
            return "今日已达上限（成功时间未知）"
        return "今日暂无成功搬砖记录"
    def run_once_api(self) -> Dict[str, Any]:
        try:
            if not self._queue_manual_run():
                return {"success": False, "message": "已有收垃圾任务正在执行"}
        except Exception as exc:
            logger.error(f"启动收垃圾任务失败：{exc.__class__.__name__}")
            return {"success": False, "message": "无法启动后台任务，请检查日志"}
        return {"success": True, "message": "任务已启动，完成后可查看详情或等待通知"}

    def _queue_craft_run(self) -> bool:
        if not self._lock.acquire(blocking=False):
            return False
        try:
            self._stop_event.clear()
            threading.Thread(target=self.run_craft_task, kwargs={"reserved": True}, daemon=True).start()
        except Exception:
            self._lock.release()
            raise
        return True

    def run_craft_api(self) -> Dict[str, Any]:
        if not self._auto_craft:
            return {"success": False, "message": "请先在配置中开启自动炼造魔丸"}
        try:
            if not self._queue_craft_run():
                return {"success": False, "message": "已有任务正在执行"}
        except Exception as exc:
            logger.error(f"启动魔丸炼造失败：{exc.__class__.__name__}")
            return {"success": False, "message": "无法启动炼造任务，请检查日志"}
        return {"success": True, "message": "炼造任务已启动，完成后可刷新查看结果"}

    def _queue_exchange_run(self, quantity: int) -> bool:
        if not self._lock.acquire(blocking=False):
            return False
        try:
            self._stop_event.clear()
            threading.Thread(
                target=self.run_exchange_task,
                kwargs={"reserved": True, "quantity": quantity},
                daemon=True,
            ).start()
        except Exception:
            self._lock.release()
            raise
        return True

    def run_exchange_api(self, request: ExchangeRequest) -> Dict[str, Any]:
        quantity = min(100, max(1, int(request.quantity)))
        try:
            if not self._queue_exchange_run(quantity):
                return {"success": False, "message": "已有任务正在执行"}
        except Exception as exc:
            logger.exception("启动魔丸出售失败")
            return {"success": False, "message": f"无法启动出售任务：{exc.__class__.__name__}"}
        return {"success": True, "message": f"已启动出售{quantity}颗魔丸，完成后可刷新查看结果"}

    def run_exchange_task(self, reserved: bool = False, scheduled: bool = False,
                          quantity: Optional[int] = None) -> Dict[str, Any]:
        with self._schedule_lock:
            if scheduled and (not self._enabled or not self._auto_exchange or self._auth_blocked):
                return {"status": "disabled", "message": "定时卖魔丸未启用或已暂停"}
            if not reserved and not self._lock.acquire(blocking=False):
                return {"status": "running", "message": "已有任务正在执行"}
            if not reserved:
                self._stop_event.clear()

        requested = min(100, max(1, int(quantity or self._exchange_quantity)))
        exchange = {"success": False, "quantity": 0, "points_gained": 0,
                    "message": "缺少有效 Cookie"}
        before_pills = None
        after_pills = None
        refreshed = False
        try:
            cookie = (self._cookie or self.__get_site_cookie() or "").strip()
            if cookie and "c_secure_pass=" in cookie:
                self._session = requests.Session()
                before = self.__fetch_inventory(cookie)
                if before is not None:
                    self._inventory = before
                    self._stats["last_update"] = time.time()
                    refreshed = True
                    before_pills = self.__inventory_count(before, "魔丸")
                    actual = min(requested, before_pills, 100)
                    if actual <= 0:
                        exchange = {"success": True, "skipped": True, "quantity": 0,
                                    "points_gained": 0, "message": "魔丸不足，跳过出售"}
                    else:
                        response = self.__request_action(cookie, "exchange_points", {"quantity": actual})
                        if response.get("timeout") or response.get("network_error"):
                            after = self.__fetch_inventory(cookie)
                            if after is not None:
                                self._inventory = after
                                after_pills = self.__inventory_count(after, "魔丸")
                            if after_pills is not None and before_pills - after_pills == actual:
                                exchange = {"success": True, "recovered": True, "quantity": actual,
                                            "points_gained": self.__safe_int(response.get("points_gained"), actual * 1000),
                                            "message": "出售请求结果不明，库存核对确认成功"}
                            else:
                                exchange = {"success": False, "uncertain": True, "quantity": actual,
                                            "message": "出售请求结果不明，库存未能核对，已停止重试"}
                        elif not response.get("success"):
                            exchange = {"success": False, "auth_failed": response.get("auth_failed", False),
                                        "quantity": actual, "message": response.get("message", "出售失败")}
                        else:
                            after = self.__fetch_inventory(cookie)
                            if after is not None:
                                self._inventory = after
                                after_pills = self.__inventory_count(after, "魔丸")
                            points = self.__safe_int(response.get("points_gained"), actual * 1000)
                            if after_pills is None or before_pills - after_pills != actual:
                                exchange = {"success": False, "uncertain": True, "quantity": actual,
                                            "points_gained": points,
                                            "message": "出售回执成功但库存核对不一致，已停止后续出售"}
                            else:
                                exchange = {"success": True, "quantity": actual,
                                            "points_gained": points,
                                            "message": response.get("message") or f"已出售{actual}颗魔丸"}
                elif self._inventory_auth_failed:
                    exchange = {"success": False, "auth_failed": True, "quantity": 0,
                                "message": "Cookie失效，请重新登录"}
                else:
                    exchange = {"success": False, "quantity": 0,
                                "message": "库存读取失败，未发送出售请求"}

            status = "auth_failed" if exchange.get("auth_failed") else (
                "partial" if exchange.get("uncertain") else (
                    "completed" if exchange.get("success") else "failed"
                )
            )
            message = (f"卖魔丸：{exchange.get('message', '未知')}；"
                       f"本次{exchange.get('quantity', 0)}颗，获得{exchange.get('points_gained', 0)}魔力；"
                       f"库存{'已刷新' if refreshed else '未刷新'}")
            self._stats.update(
                exchange_result=message,
                exchange_last_run=time.time(),
                exchange_points=exchange.get("points_gained", 0),
                exchange_quantity=exchange.get("quantity", 0),
                last_result=message,
                last_run=time.time(),
                inventory_refreshed=refreshed,
                total_items_count=sum(item.get("count", 0) for item in self._inventory.values()),
            )
            result = self.__new_result(status=status, message=message)
            result["data"] = {
                "exchange": exchange,
                "before_pills": before_pills,
                "after_pills": after_pills,
                "inventory_refreshed": refreshed,
            }
            history = self._stats.get("history", [])
            history.append({"time": result["timestamp"], "result": message, "status": status,
                            "clean": {"message": "未执行"}, "brick": {"message": "未执行"},
                            "craft": {"message": "未执行"}, "exchange": exchange,
                            **result["data"]})
            self._stats["history"] = history[-20:]
            logger.info(f"思齐卖魔丸任务结束：状态={status}，{message}，出售前={before_pills if before_pills is not None else '未知'}，出售后={after_pills if after_pills is not None else '未知'}")
            self.__finish_task(result, notify=True)
            return result
        except Exception:
            logger.exception("思齐卖魔丸任务异常")
            result = self.__new_result(status="error", message="卖魔丸任务异常，请检查日志")
            self.__finish_task(result, notify=True)
            return result
        finally:
            try:
                if self._session is not None:
                    self._session.close()
            finally:
                self._session = None
                self._lock.release()

    @staticmethod
    def __inventory_count(inventory: Dict[str, Dict[str, Any]], name: str) -> int:
        item = inventory.get(name, {}) if isinstance(inventory, dict) else {}
        value = item.get("count") if isinstance(item, dict) else item
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return 0
        return value

    def run_craft_task(self, reserved: bool = False) -> Dict[str, Any]:
        with self._schedule_lock:
            if not reserved and not self._lock.acquire(blocking=False):
                return {"status": "running", "message": "已有任务正在执行"}
            if not reserved:
                self._stop_event.clear()
        craft = {"success": False, "crafted": 0, "message": "缺少有效 Cookie"}
        refreshed = False
        self._inventory_auth_failed = False
        try:
            cookie = (self._cookie or self.__get_site_cookie() or "").strip()
            if cookie and "c_secure_pass=" in cookie:
                self._session = requests.Session()
                inventory = self.__fetch_inventory(cookie)
                if inventory is not None:
                    self._inventory = inventory
                    self._stats["last_update"] = time.time()
                    refreshed = True
                    craft = self.__craft_magic_pills(cookie)
                elif self._inventory_auth_failed:
                    craft = {"success": False, "auth_failed": True, "crafted": 0,
                             "message": "Cookie失效，请重新登录"}
                else:
                    craft = {"success": False, "crafted": 0,
                             "message": "库存读取失败，跳过炼造以避免误消耗"}
            status = "auth_failed" if craft.get("auth_failed") else (
                "cancelled" if craft.get("cancelled") else ("completed" if craft.get("success") else "partial")
            )
            message = f"炼造：{craft.get('message', '未知')}；库存{'已刷新' if refreshed else '未刷新'}"
            self._stats.update(craft_result=craft.get("message", "未知"), inventory_refreshed=refreshed,
                               total_items_count=sum(item.get("count", 0) for item in self._inventory.values()),
                               last_result=message, last_run=time.time())
            result = self.__new_result(status=status, message=message)
            result["data"] = {"craft": craft, "inventory_refreshed": refreshed}
            history = self._stats.get("history", [])
            history.append({"time": result["timestamp"], "result": message, "status": status,
                            "clean": {"message": "未执行"}, "brick": {"message": "未执行"},
                            "craft": craft, **result["data"]})
            self._stats["history"] = history[-20:]
            logger.info(f"思齐炼造任务结束：状态={status}，{message}，本次炼造={craft.get('crafted', 0)}，库存刷新={'是' if refreshed else '否'}")
            self.__finish_task(result, notify=True)
            return result
        except Exception as exc:
            logger.exception("思齐炼造任务异常")
            result = self.__new_result(status="error", message="炼造任务异常，请检查日志")
            self.__finish_task(result, notify=True)
            return result
        finally:
            try:
                if self._session is not None:
                    self._session.close()
            finally:
                self._session = None
                self._lock.release()
    def get_config_api(self) -> Dict[str, Any]:
        return {
            "enabled": self._enabled, "notify": self._notify,
            "auto_brick": self._auto_brick, "auto_craft": self._auto_craft,
            "craft_quantity": self._craft_quantity,
            "craft_until_exhausted": self._craft_until_exhausted, "cookie": self._cookie,
            "auto_exchange": self._auto_exchange,
            "exchange_quantity": self._exchange_quantity,
            "exchange_cron": self._exchange_cron,
            "schedule_mode": self._schedule_mode, "cron": self._cron,
            "interval_minutes": self._interval_minutes, "brick_cron": self._brick_cron,
            "brick_retry_limit": self._brick_retry_limit, "run_once": False,
        }

    def save_config_api(self, config: CleanBeachConfig) -> Dict[str, Any]:
        config = CleanBeachConfig.model_validate(config)
        with self._schedule_lock:
            if not self._lock.acquire(blocking=False):
                return {"success": False, "message": "任务执行中，请结束后再保存配置"}
            try:
                values = CleanBeachConfig.model_validate({
                    **self.get_config_api(), **config.model_dump(exclude_unset=True),
                }).model_dump()
                run_once = values.pop("run_once")
                # 运行缓存只来自当前实例，客户端不能清除不确定写入等保护标记。
                values.update(run_once=False, stats=self._stats, inventory=self._inventory)
                self.update_config(values)
                self.init_plugin(values, _config_lock_held=True)
                update_plugin_job(self.__class__.__name__)
            except Exception as exc:
                logger.error(f"保存思齐配置失败：{exc.__class__.__name__}")
                return {"success": False, "message": "配置保存或定时任务刷新失败，请检查日志并重载插件"}
            finally:
                self._lock.release()
        message = "配置已保存"
        if run_once:
            message += f"；{self.run_once_api()['message']}"
        return {"success": True, "message": message, "config": self.get_config_api()}

    def get_stats_api(self) -> Dict[str, Any]:
        schedule = ("按站点冷却" if self._schedule_mode == "auto" else
                    f"每{self._interval_minutes}分钟" if self._schedule_mode == "interval" else
                    f"Cron: {self._cron}")
        last_result = self._stats.get("last_result", "-")
        result_parts = []
        if "clean_result" in self._stats:
            result_parts.append(f"清理：{self._stats['clean_result']}")
        if "brick_result" in self._stats:
            result_parts.append(f"搬砖：{self._stats['brick_result']}")
        if "exchange_result" in self._stats:
            result_parts.append(f"卖魔丸：{self._stats['exchange_result']}")
        if result_parts:
            last_result = "；".join(result_parts)
        reset_at = self._stats.get("brick_day_reset_at")
        daily_bricks = self._stats.get("daily_bricks") if self.__valid_due(reset_at) and time.time() < reset_at else None
        return {
            "success": True,
            "data": {
                "stats": dict(self._stats),
                "inventory": dict(self._inventory),
                "display": {
                    "schedule": schedule,
                    "beach_next": self.__due_text("beach_due_at", compact=True),
                    "brick_next": self.__due_text("brick_due_at", compact=True) if self._auto_brick else "未开启",
                    "brick_today_result": self.__brick_today_result(), "last_result": last_result,
                    "running": self._lock.locked(), "enabled": self._enabled,
                    "auto_brick": self._auto_brick, "auto_craft": self._auto_craft,
                    "craft_quantity": self._craft_quantity,
                    "craft_until_exhausted": self._craft_until_exhausted,
                    "craft_result": self._stats.get("craft_result", "今日未执行炼造"),
                    "auto_exchange": self._auto_exchange,
                    "exchange_quantity": self._exchange_quantity,
                    "exchange_cron": self._exchange_cron,
                    "exchange_next": self.__exchange_next_text() if self._auto_exchange else "未开启",
                    "exchange_result": self._stats.get("exchange_result", "今日未执行卖魔丸"),
                    "exchange_points": self._stats.get("exchange_points", 0),
                    "auth_blocked": self._auth_blocked,
                    "version": self.plugin_version, "timezone": settings.TZ,
                    "daily_bricks": daily_bricks,
                },
            }
        }

    @eventmanager.register(EventType.PluginAction)
    def run_once_command(self, event: Event = None):
        event_data = event.event_data if event else {}
        if not isinstance(event_data, dict) or event_data.get("action") != "siqi_clean_beach":
            return
        channel = event_data.get("channel")
        userid = event_data.get("user")
        try:
            launched = self._queue_manual_run()
        except Exception:
            logger.exception("启动思齐收垃圾命令失败")
            launched = False
        self.post_message(
            channel=channel,
            userid=userid,
            mtype=NotificationType.Plugin,
            title="【思齐自动收垃圾插件】",
            text="任务已启动，完成后会发送通知。" if launched else "已有收垃圾任务正在执行或无法启动。"
        )
    @staticmethod
    def __valid_due(value) -> bool:
        return (not isinstance(value, bool) and isinstance(value, (int, float))
                and 0 < value < 253402300800 and math.isfinite(value))

    def __due_text(self, key: str, compact: bool = False) -> str:
        if key == "brick_due_at" and self._brick_cron_error:
            return self._brick_cron_error
        if (self._schedule_mode == "auto" or key == "brick_due_at" and self._brick_cron) and self._auth_blocked:
            return "等待更新 Cookie"
        due = self._stats.get(key)
        if not self.__valid_due(due):
            return "等待首次同步" if due is None else "时间异常，等待重新同步"
        if (self._schedule_mode == "auto" or key == "brick_due_at" and self._brick_cron) and self.__valid_due(self._next_run_at):
            due = max(due, self._next_run_at)
        try:
            local_due = datetime.fromtimestamp(due, ZoneInfo(settings.TZ))
            if compact:
                return f"{local_due:%Y-%m-%d %H:%M}"
            remaining = max(0, int(due - time.time()))
            return f"{local_due:%Y-%m-%d %H:%M:%S}（约{remaining // 3600}:{remaining // 60 % 60:02d}:{remaining % 60:02d}）"
        except (ValueError, OverflowError, OSError):
            return "时间异常，等待重新同步"

    def __exchange_next_text(self) -> str:
        try:
            trigger = CronTrigger.from_crontab(self._exchange_cron, timezone=ZoneInfo(settings.TZ))
            now = datetime.now(ZoneInfo(settings.TZ))
            next_fire = trigger.get_next_fire_time(None, now)
            return next_fire.strftime("%Y-%m-%d %H:%M") if next_fire else "等待下一次调度"
        except (TypeError, ValueError, AttributeError):
            return "卖魔丸 Cron 无效"

    def run_clean_task(self, reserved: bool = False, scheduled: bool = False,
                       generation: Optional[int] = None, brick_only: bool = False) -> Dict[str, Any]:
        with self._schedule_lock:
            if scheduled and (not self._enabled or self._stopped or self._auth_blocked
                              or (generation is not None and generation != self._schedule_generation)):
                return {"status": "disabled", "message": "定时任务已取消或暂停"}
            if not reserved and not self._lock.acquire(blocking=False):
                return {"status": "running", "message": "已有任务正在执行"}
            if not reserved:
                self._stop_event.clear()
            run_generation = self._schedule_generation
        auto = scheduled and self._schedule_mode == "auto"
        now = time.time()
        beach_at, brick_at = self._stats.get("beach_due_at"), self._stats.get("brick_due_at")
        clean_due = not brick_only and (not auto or not self.__valid_due(beach_at) or now >= beach_at)
        brick_timed = auto or bool(self._brick_cron) or bool(self._stats.get("brick_retry_count")) or brick_only
        brick_due = self._auto_brick and (not scheduled or not self._brick_cron_error and (
            not brick_timed or not self.__valid_due(brick_at) or now >= brick_at))
        craft_due = self._auto_craft and not scheduled
        if scheduled and not clean_due and not brick_due:
            self._lock.release()
            return {"status": "waiting", "message": "等待站点冷却到期"}
        clean = {"success": True, "message": "本轮未安排清理" if brick_only else "沙滩冷却中，正常等待", "skipped": True, "trash": 0}
        brick = {"success": True, "message": "未到每日搬砖时间，正常等待" if self._auto_brick else "未开启",
                 "skipped": True, "bricks_moved": 0}
        craft = {"success": True, "message": "未开启", "skipped": True, "crafted": 0}
        refreshed = False
        clean_ran = brick_ran = craft_ran = False
        beach_started_at = None
        preflight_failed = False
        prefetched = False
        self._stats["inventory_refreshed"] = False
        self._stats["beach_cooldown_refreshed"] = False
        self._inventory_auth_failed = False
        try:
            cookie = (self._cookie or self.__get_site_cookie() or "").strip()
            if not cookie or "c_secure_pass=" not in cookie:
                clean = {"success": False, "auth_failed": True, "message": "缺少有效 Cookie"}
            else:
                # 每轮共用连接池，避免50次搬砖反复建立TLS连接。
                self._session = requests.Session()
                if auto and clean_due and (not self.__valid_due(beach_at) or self._stats.get("beach_needs_sync")):
                    prefetched = True
                    inventory = self.__fetch_inventory(cookie)
                    if inventory is not None:
                        self._inventory = inventory
                        self._stats["last_update"] = time.time()
                        refreshed = True
                    if self._stats.get("beach_cooldown_refreshed"):
                        clean_due = time.time() >= self._stats["beach_due_at"]
                    else:
                        preflight_failed = True
                        clean_due = False
                        clean = {"success": False, "auth_failed": self._inventory_auth_failed,
                                 "message": "Cookie失效，请重新登录" if self._inventory_auth_failed else "沙滩冷却同步失败，未发送清理请求"}
                if clean_due:
                    clean_ran = True
                    refreshed = False
                    clean = self.__enter_beach(cookie)
                    if clean.get("success"):
                        # 网页在进入沙滩成功时开始两小时冷却，收集失败也不能立即重进。
                        beach_started_at = clean["_received_at"]
                        clean = self.__collect_trash(cookie)
                    elif "冷却" in clean.get("message", "") and not clean.get("auth_failed"):
                        clean.update(success=True, skipped=True)
                if clean.get("auth_failed"):
                    brick["message"] = "认证失败，停止后续请求"
                    brick["success"] = False
                    brick["auth_failed"] = True
                else:
                    if brick_due:
                        brick_ran = True
                        brick = self.__move_bricks(cookie)
                        if not brick.get("skipped"):
                            refreshed = False
                    if (not brick.get("auth_failed") and not self._stop_event.is_set()
                            and (not prefetched or clean_ran or (brick_ran and not brick.get("skipped")))):
                        inventory = self.__fetch_inventory(cookie)
                        if inventory is not None:
                            self._inventory = inventory
                            self._stats["last_update"] = time.time()
                            refreshed = True
                    if craft_due and not clean.get("auth_failed") and not brick.get("auth_failed"):
                        craft_ran = True
                        if refreshed:
                            craft = self.__craft_magic_pills(cookie)
                            refreshed = refreshed or craft.get("inventory_refreshed", False)
                        else:
                            craft = {"success": False, "message": "库存未刷新，跳过炼造以避免误消耗", "crafted": 0}
            if self._inventory_auth_failed:
                clean.update(success=False, auth_failed=True, message="Cookie失效，请重新登录")
            if clean.get("auth_failed"):
                brick.update(success=False, auth_failed=True, message="认证失败，停止后续请求")
            status = "auth_failed" if clean.get("auth_failed") or brick.get("auth_failed") or craft.get("auth_failed") else (
                "cancelled" if clean.get("cancelled") or brick.get("cancelled") or craft.get("cancelled") else (
                    "completed" if clean.get("success") and brick.get("success")
                    and (not craft_ran or craft.get("success")) else "partial"
                )
            )
        except Exception as exc:
            logger.exception("思齐任务异常")
            status = "error"
            clean["message"] = "任务异常，请检查日志"
        finally:
            try:
                total = sum(item.get("count", 0) for item in self._inventory.values())
                stock = self._inventory.get("砖块", {}).get("count")
                clean_text = clean.get("message", "未执行")
                if clean.get("success") and not clean.get("skipped"):
                    clean_text = f"收集{clean['trash']}个垃圾" if clean.get("trash") is not None else "收集成功（数量未知）"
                brick_text = brick.get("message", "未知")
                craft_text = craft.get("message", "未执行")
                daily = brick.get("daily_bricks") if brick_ran else self._stats.get("daily_bricks")
                moved = brick.get("bricks_moved", 0)
                message = (f"清理：{clean_text}；搬砖：{brick_text}；本次{moved}块，"
                           f"今日{daily if daily is not None else '未知'}/50，库存{stock if stock is not None else '未知'}"
                           f"（{'本次已刷新' if refreshed else '缓存，非本次刷新'}）")
                if craft_ran:
                    message += f"；炼造：{craft_text}"
                record = not ((auto or brick_only) and status == "completed" and clean.get("skipped") and brick.get("skipped"))
                if record:
                    self._stats.update(clean_result=clean_text, brick_result=brick_text,
                                       craft_result=craft_text if craft_ran else self._stats.get("craft_result", "今日未执行炼造"),
                                       bricks_moved=moved, last_result=message, last_run=time.time())
                self._stats.update(inventory_refreshed=refreshed, total_items_count=total)
                if brick_ran:
                    self._stats["daily_bricks"] = daily
                    self.__record_brick_success(brick)
                if not record:
                    status = "waiting"
                result = self.__new_result(status=status, message=message)
                result["data"] = {"clean": clean, "brick": brick, "craft": craft,
                                  "trash": clean.get("trash", 0),
                                  "total_count": total, "brick_inventory": stock, "inventory_refreshed": refreshed}
                if record:
                    history = self._stats.get("history", [])
                    history.append({"time": result["timestamp"], "result": message, "status": status,
                                    "total_count": total, **result["data"]})
                    self._stats["history"] = history[-20:]
                if self._stats.get("beach_cooldown_refreshed"):
                    self._stats["beach_retry_count"] = 0
                elif beach_started_at is not None:
                    self._stats["beach_due_at"] = beach_started_at + 7200 + 15
                    self._stats["beach_due_source"] = "进入沙滩成功时间＋两小时"
                    self._stats["beach_retry_count"] = 0
                    self._stats["beach_needs_sync"] = False
                elif clean_due or preflight_failed or clean.get("auth_failed"):
                    self._stats["beach_due_at"] = self.__retry_due("beach")
                    self._stats["beach_due_source"] = "同步或执行失败，等待重查"
                    self._stats["beach_needs_sync"] = True
                if brick_ran:
                    self.__plan_brick(brick)
                if status == "auth_failed" and run_generation == self._schedule_generation:
                    self._auth_blocked = True
                elif status == "completed" and run_generation == self._schedule_generation:
                    self._auth_blocked = False
                logger.info(f"思齐任务结束：状态={status}，清理={clean_text}，搬砖={brick_text}，本次搬砖={moved}，今日搬砖={daily if daily is not None else '未知'}/50，库存={stock if stock is not None else '未知'}，库存刷新={'是' if refreshed else '否'}")
                self.__finish_task(result, notify=record)
            finally:
                try:
                    if self._session is not None:
                        self._session.close()
                finally:
                    self._session = None
                    self._lock.release()
                    self.__schedule_next()
        return result

    def __request_action(self, cookie: str, action: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """只接受 JSON；不跟随写请求重定向，也不重试写请求。"""
        if self._stop_event.is_set():
            return {"success": False, "cancelled": True, "message": "插件停止或配置已重载，停止后续请求"}
        started = time.monotonic()
        detail = []
        if payload and payload.get("recipe_id") is not None:
            recipe_id = payload.get("recipe_id")
            recipe = self.CRAFT_RECIPES.get(recipe_id, {})
            detail.append(f"配方={recipe_id}{recipe.get('name', '')}")
        if payload and payload.get("quantity") is not None:
            detail.append(f"数量={payload.get('quantity')}")
        suffix = f"，{'，'.join(detail)}" if detail else ""
        logger.info(f"思齐请求开始：action={action}{suffix}")
        try:
            cookies = self.__cookie_to_dict(cookie)
            http = self._session if self._session is not None else requests
            request_data = {"action": action}
            if payload:
                request_data.update(payload)
            response = http.post(
                self.MOWAN_URL,
                headers={"content-type": "application/x-www-form-urlencoded",
                         "user-agent": self._user_agent, "accept": "application/json",
                         "origin": self.BASE_URL, "referer": self.MOWAN_URL},
                cookies=cookies, data=request_data,
                timeout=(10, 30),
                verify=True, allow_redirects=False,
            )
            if response.status_code in {401, 403} or "login" in response.headers.get("Location", "").lower():
                logger.warning(f"思齐请求结束：action={action}，HTTP {response.status_code}，结果=认证失败，耗时{time.monotonic() - started:.2f}秒")
                return {"success": False, "auth_failed": True, "message": "Cookie失效或访问被拒绝"}
            if response.status_code != 200:
                logger.warning(f"思齐请求结束：action={action}，HTTP {response.status_code}，结果=HTTP失败，耗时{time.monotonic() - started:.2f}秒")
                return {"success": False, "message": f"HTTP {response.status_code}"}
            try:
                data = response.json()
            except ValueError:
                soup = BeautifulSoup(response.text, "html.parser")
                auth = bool(soup.select_one("form[action*='login'], input[type='password']"))
                return {"success": False, "auth_failed": auth,
                        "message": "Cookie失效，请重新登录" if auth else "返回非JSON响应"}
            if isinstance(data, dict) and "success" not in data and action in {"enter_beach", "collect_all_trash"}:
                # 保留原沙滩接口的 JSON status 合约，搬砖仍要求布尔 success。
                if data.get("status") == "success":
                    data["success"] = True
            if not isinstance(data, dict) or not isinstance(data.get("success"), bool):
                logger.warning(f"思齐请求结束：action={action}，HTTP 200，结果=响应格式异常，耗时{time.monotonic() - started:.2f}秒")
                return {"success": False, "message": "响应缺少布尔 success 字段"}
            message = str(data.get("message", ""))[:500]
            for secret in [cookie, *cookies.values()]:
                if secret:
                    message = message.replace(secret, "[已隐藏]")
            data["message"] = message
            data["_received_at"] = time.time()
            if not data["success"]:
                data["auth_failed"] = bool(re.search(r"登录|cookie.*(?:失效|过期|无效|invalid|expired)|login|unauth|not logged in", message, re.I))
                data["message"] = message or "服务端业务失败"
            result_detail = [f"success={data.get('success')}", f"message={data.get('message') or '无'}"]
            for key, label in (("daily_bricks", "今日搬砖"), ("bricks_moved", "本次搬砖"),
                               ("collected", "收集数量"), ("trash", "垃圾数量"), ("crafted", "炼造数量"),
                               ("points_gained", "获得魔力")):
                if key in data:
                    result_detail.append(f"{label}={data.get(key)}")
            logger.info(f"思齐请求结束：action={action}，HTTP 200，{'，'.join(result_detail)}，耗时{time.monotonic() - started:.2f}秒")
            return data
        except requests.Timeout as exc:
            logger.warning(f"思齐请求超时：action={action}, 类型={exc.__class__.__name__}, 耗时{time.monotonic() - started:.2f}秒")
            return {"success": False, "timeout": True, "message": "请求超时，操作结果待核对"}
        except (requests.RequestException, ValueError) as exc:
            # 网络异常文本可能带敏感请求信息，只保存异常类型。
            logger.warning(f"思齐请求失败：action={action}，类型={exc.__class__.__name__}，耗时{time.monotonic() - started:.2f}秒")
            return {"success": False, "message": f"请求失败：{exc.__class__.__name__}"}

    def __sync_game_state(self, cookie: str) -> Dict[str, Any]:
        # 状态查询可安全重试一次；任何游戏写入请求均不重试。
        for attempt in range(2):
            result = self.__request_action(cookie, "sync_game_state")
            if not result.get("timeout"):
                return result
            if attempt == 0:
                logger.warning("思齐状态同步超时，2秒后仅重试一次状态查询")
                time.sleep(2)
        return {**result, "message": "状态同步连续两次超时"}

    def __enter_beach(self, cookie: str) -> Dict[str, Any]:
        return self.__request_action(cookie, "enter_beach")

    def __collect_trash(self, cookie: str) -> Dict[str, Any]:
        result = self.__request_action(cookie, "collect_all_trash")
        if result.get("success"):
            data = result.get("data")
            data = data if isinstance(data, dict) else {}
            items = result.get("collected_items", data.get("collected_items"))
            count = data.get("collected", result.get("collected"))
            if isinstance(items, dict) and all(
                    isinstance(name, str) and name and not isinstance(value, bool)
                    and (isinstance(value, int) and value >= 0
                         or isinstance(value, str) and re.fullmatch(r"[0-9]+", value))
                    for name, value in items.items()):
                count = sum(int(value) for value in items.values())
            if count is None:
                found = re.search(r'收集了?\s*(\d+)\s*个?垃圾', result.get("message", ""))
                count = int(found.group(1)) if found else None
            if isinstance(count, str) and re.fullmatch(r"[0-9]+", count):
                count = int(count)
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                count = None  # JSON业务成功与数量是否已知分别记录，不用库存变化猜测本次数量。
            result["trash"] = count
        return result

    @staticmethod
    def __valid_brick_state(data: Dict[str, Any], sync: bool = False) -> bool:
        fields = ["daily_bricks", "server_now", "next_brick_reset_ts"]
        fields += ["last_brick_time"] if sync else ["bricks_moved"]
        if any(isinstance(data.get(k), bool) or not isinstance(data.get(k), int) or data[k] < 0 for k in fields):
            return False
        reset = data.get("last_daily_reset")
        return (isinstance(reset, (str, int)) and not isinstance(reset, bool) and reset != ""
                and 0 <= data["daily_bricks"] <= 50
                and data["server_now"] > 0
                and 0 < data["next_brick_reset_ts"] - data["server_now"] <= 172800)

    def __move_bricks(self, cookie: str) -> Dict[str, Any]:
        result = {"success": False, "message": "状态同步失败", "bricks_moved": 0}
        state = self.__sync_game_state(cookie)
        if not state.get("success"):
            if state.get("timeout"):
                state["message"] = "搬砖前状态同步超时，未发送搬砖请求"
            return {**result, **state, "bricks_moved": 0}
        if not self.__valid_brick_state(state, sync=True):
            return {**result, "message": "状态同步字段缺失或异常"}
        result.update(daily_bricks=state["daily_bricks"], last_daily_reset=state["last_daily_reset"],
                      server_now=state["server_now"], next_brick_reset_ts=state["next_brick_reset_ts"],
                      _received_at=state["_received_at"])
        if state["daily_bricks"] >= 50:
            return {**result, "success": True, "skipped": True, "message": "已达每日上限，正常跳过"}
        uncertain = self._stats.get("brick_uncertain_reset")
        if uncertain is not None and uncertain == state["last_daily_reset"]:
            # 用本轮新同步的服务端状态重新核对不确定写入。只要当天仍未达
            # 50，就按退避策略继续补做，避免一次网络异常把任务永久卡到次日。
            logger.warning("上次搬砖写入结果不确定，已重新同步当天数量，继续完成每日目标")
        self._stats.pop("brick_uncertain_reset", None)
        # 最多50次，串行间隔2秒；每次必须有服务端数量进展。
        for attempt in range(50):
            if attempt:
                time.sleep(2)
            response = self.__request_action(cookie, "move_brick")
            if response.get("timeout"):
                synced = self.__sync_game_state(cookie)
                if synced.get("success") and self.__valid_brick_state(synced, sync=True):
                    if synced["last_daily_reset"] == state["last_daily_reset"] and synced["daily_bricks"] > state["daily_bricks"]:
                        result["bricks_moved"] += synced["daily_bricks"] - state["daily_bricks"]
                        result["recovered_from_sync"] = True
                        self._stats["brick_last_run_server"] = synced["server_now"]
                    result.update({k: synced[k] for k in ("daily_bricks", "server_now", "last_daily_reset", "next_brick_reset_ts", "_received_at")})
                self._stats["brick_uncertain_reset"] = result["last_daily_reset"]
                return {**result, "auth_failed": synced.get("auth_failed", False),
                        "message": ("搬砖超时，状态已同步；将按重试策略继续"
                                    if synced.get("success") and self.__valid_brick_state(synced, sync=True)
                                    else "搬砖超时，后续状态同步失败，结果仍不确定")}
            if response.get("cancelled"):
                return {**result, "cancelled": True, "message": response["message"]}
            if not response.get("success"):
                # 失败也可能携带当天计数，但不把它算成本次成功增量。
                if self.__valid_brick_state({**response, "bricks_moved": 0}):
                    result.update({k: response[k] for k in ("daily_bricks", "server_now", "last_daily_reset", "next_brick_reset_ts", "_received_at")})
                    if response["daily_bricks"] == 50 and not response.get("auth_failed"):
                        return {**result, "success": True, "message": "已达每日上限，正常跳过"}
                    if (not response.get("auth_failed") and response["last_daily_reset"] == state["last_daily_reset"]
                            and response["daily_bricks"] == state["daily_bricks"]
                            and response["server_now"] >= state["server_now"]):
                        # 服务端明确业务失败且当天计数未变，允许稍后重新同步再重试。
                        return {**result, "message": response["message"]}
                self._stats["brick_uncertain_reset"] = result["last_daily_reset"]
                return {**result, "auth_failed": response.get("auth_failed", False), "message": response["message"]}
            if not self.__valid_brick_state(response):
                self._stats["brick_uncertain_reset"] = state["last_daily_reset"]
                return {**result, "message": "搬砖响应字段缺失或异常，停止"}
            moved = response["bricks_moved"]
            result.update({k: response[k] for k in ("daily_bricks", "server_now", "last_daily_reset", "next_brick_reset_ts", "_received_at")})
            if (response["last_daily_reset"] != state["last_daily_reset"] or moved <= 0
                    or response["daily_bricks"] - state["daily_bricks"] != moved
                    or response["server_now"] < state["server_now"]):
                self._stats["brick_uncertain_reset"] = response["last_daily_reset"]
                return {**result, "message": "状态无进展、增量不一致或跨日重置，停止"}
            result["bricks_moved"] += moved
            logger.info(f"搬砖已确认：本次增量{moved}块，累计{result['bricks_moved']}块，今日{response['daily_bricks']}/50")
            self._stats["brick_last_run_server"] = response["server_now"]
            state = response
            if state["daily_bricks"] >= 50:
                return {**result, "success": True, "message": "搬砖完成，已达每日上限"}
        return {**result, "message": "已达最大请求次数，停止"}

    @classmethod
    def __magic_craft_plan(cls, inventory: Dict[str, Dict[str, Any]], target: int = 25):
        """根据当前库存计算完整中间材料链，返回配方数量，不猜测缺失库存。"""
        counts = {}
        for name, item in inventory.items():
            value = item.get("count") if isinstance(item, dict) else item
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return None, "库存字段异常，停止炼造"
            counts[name] = value
        required_names = {
            "砖块", "木材", "塑料袋", "瓶子", "螺丝", "旧电池", "破铜片",
            "木工件", "塑料件", "简易工具", "能量碎片", "魔丸胚胎", "魔丸",
        }
        if not required_names.issubset(counts):
            return None, "库存字段不完整，停止炼造"
        target = max(0, min(25, int(target)))
        for quantity in range(target, 0, -1):
            embryos = max(0, quantity * 2 - counts["魔丸胚胎"])
            tools = max(0, embryos - counts["简易工具"])
            energy = max(0, embryos - counts["能量碎片"])
            wood_parts = max(0, tools * 2 - counts["木工件"])
            plastic_parts = max(0, energy * 2 - counts["塑料件"])
            demands = {
                "砖块": quantity * 10 + wood_parts * 5 + plastic_parts * 5,
                "木材": wood_parts,
                "塑料袋": wood_parts + plastic_parts,
                "瓶子": plastic_parts,
                "螺丝": tools * 2,
                "旧电池": energy,
                "破铜片": embryos,
            }
            if all(counts[name] >= needed for name, needed in demands.items()):
                return {
                    1: wood_parts,
                    2: plastic_parts,
                    3: tools,
                    4: energy,
                    5: embryos,
                    6: quantity,
                }, f"计划炼造{quantity}颗魔丸"
        return {}, "材料不足，无法炼造魔丸"

    def __craft_magic_pills(self, cookie: str) -> Dict[str, Any]:
        max_mode = self._craft_until_exhausted
        total_crafted = 0
        completed = {}
        while True:
            plan, planning_message = self.__magic_craft_plan(self._inventory, self._craft_quantity)
            if plan is None:
                return {"success": False, "message": planning_message, "crafted": total_crafted,
                        "steps": completed, "inventory_refreshed": total_crafted > 0}
            if not plan:
                self._stats.pop("craft_uncertain", None)
                if total_crafted:
                    return {"success": True, "skipped": False, "crafted": total_crafted,
                            "steps": completed, "inventory_refreshed": True,
                            "message": f"已炼造{total_crafted}颗魔丸，剩余材料不足"}
                return {"success": True, "skipped": True, "message": planning_message, "crafted": 0}

            before_signature = tuple(sorted(
                (name, item.get("count") if isinstance(item, dict) else item)
                for name, item in self._inventory.items()
            ))
            batch_target = plan[6]
            for recipe_id in range(1, 7):
                remaining = plan.get(recipe_id, 0)
                while remaining > 0:
                    batch = min(remaining, self.CRAFT_MAX_BATCH[recipe_id])
                    response = self.__request_action(
                        cookie, "craft_item", {"recipe_id": recipe_id, "quantity": batch}
                    )
                    if response.get("cancelled"):
                        return {"success": False, "cancelled": True, "message": response["message"],
                                "crafted": total_crafted, "steps": completed}
                    if not response.get("success"):
                        refreshed = self.__fetch_inventory(cookie)
                        if refreshed is not None:
                            self._inventory = refreshed
                        self._stats["craft_uncertain"] = True
                        return {
                            "success": False,
                            "auth_failed": response.get("auth_failed", False),
                            "timeout": response.get("timeout", False),
                            "message": f"{self.CRAFT_RECIPES[recipe_id]['name']}炼造失败，已停止后续步骤：{response.get('message', '结果未知')}",
                            "crafted": total_crafted,
                            "steps": completed,
                            "inventory_refreshed": refreshed is not None,
                        }
                    completed[recipe_id] = completed.get(recipe_id, 0) + batch
                    remaining -= batch
                    refreshed = self.__fetch_inventory(cookie)
                    if refreshed is None:
                        self._stats["craft_uncertain"] = True
                        return {
                            "success": False,
                            "message": f"{self.CRAFT_RECIPES[recipe_id]['name']}已提交，但库存复核失败，停止后续步骤",
                            "crafted": total_crafted,
                            "steps": completed,
                            "inventory_refreshed": False,
                        }
                    self._inventory = refreshed

            after_signature = tuple(sorted(
                (name, item.get("count") if isinstance(item, dict) else item)
                for name, item in self._inventory.items()
            ))
            if after_signature == before_signature:
                self._stats["craft_uncertain"] = True
                return {"success": False, "message": "炼造回执成功但库存没有变化，停止后续步骤",
                        "crafted": total_crafted, "steps": completed, "inventory_refreshed": True}
            total_crafted += batch_target
            if not max_mode:
                self._stats.pop("craft_uncertain", None)
                return {"success": True, "skipped": False, "crafted": total_crafted,
                        "steps": completed, "inventory_refreshed": True,
                        "message": f"已按设置炼造{total_crafted}颗魔丸"}

    def __fetch_inventory(self, cookie: str) -> Optional[Dict[str, Any]]:
        """从库存 DOM 解析数据，避免正则匹配嵌套 div 时截断内容。"""
        started = time.monotonic()
        logger.info("思齐库存读取开始")
        try:
            http = self._session if self._session is not None else requests
            response = http.get(
                self.MOWAN_URL,
                headers={
                    "accept": "text/html,application/xhtml+xml",
                    "user-agent": self._user_agent,
                },
                cookies=self.__cookie_to_dict(cookie),
                timeout=(10, 30),
                verify=True,
                allow_redirects=False,
            )
            if response.status_code != 200:
                if response.status_code in {401, 403} or "login" in response.headers.get("Location", "").lower():
                    self._inventory_auth_failed = True
                logger.warning(f"思齐库存读取结束：HTTP {response.status_code}，结果=失败，耗时{time.monotonic() - started:.2f}秒")
                return None
            soup = BeautifulSoup(response.text, "html.parser")
            if soup.select_one("form[action*='login'], input[type='password']"):
                self._inventory_auth_failed = True
                logger.warning(f"思齐库存读取结束：结果=Cookie失效，耗时{time.monotonic() - started:.2f}秒")
                return None
            self.__read_beach_cooldown(soup)
            inventory: Dict[str, Any] = {}
            for item in soup.select(".inventory-item"):
                name_node = item.select_one(".item-name")
                count_node = item.select_one(".item-count")
                if name_node is None or count_node is None:
                    logger.warning("库存条目字段缺失，保留本地缓存")
                    return None
                name = name_node.get_text(" ", strip=True)
                raw_count = count_node.get_text(" ", strip=True)
                matched = re.fullmatch(r"(\d+|\d{1,3}(?:,\d{3})+)\s*(?:个|块)?", raw_count)
                if not name or name in inventory or not matched:
                    logger.warning("库存条目名称或数量异常，保留本地缓存")
                    return None
                count = int(matched.group(1).replace(",", ""))
                icon_node = item.select_one(".item-icon")
                inventory[name] = {
                    "name": name,
                    "count": count,
                    "icon": icon_node.get_text(" ", strip=True) if icon_node else self.ITEM_ICONS.get(name, "📦"),
                }
            # 页面结构变化时返回 None，避免用空数据覆盖用户历史库存。
            if not inventory and not soup.select_one(".inventory-grid"):
                logger.warning("未找到思齐库存容器，保留本地缓存并等待更新")
                return None
            total = sum(item["count"] for item in inventory.values())
            logger.info(f"思齐库存读取结束：物品种类={len(inventory)}，总数量={total}，砖块={inventory.get('砖块', {}).get('count', '未知')}，魔丸={inventory.get('魔丸', {}).get('count', '未知')}，耗时{time.monotonic() - started:.2f}秒")
            return inventory
        except requests.RequestException as exc:
            logger.warning(f"思齐库存读取失败：类型={exc.__class__.__name__}，耗时{time.monotonic() - started:.2f}秒")
            return None
        except Exception as exc:
            logger.exception("思齐库存解析失败")
            return None

    def __read_beach_cooldown(self, soup):
        """只解析初始化数字，不执行站点 JavaScript，不采信变化中的倒计时文本。"""
        for script in soup.find_all("script"):
            bootstrap = re.search(r"\b(?:let|const|var)\s+gameData\s*=\s*\{(.*?)\};", script.get_text(), re.S)
            if not bootstrap:
                continue
            source = bootstrap.group(1)
            server_time = re.search(r"\bserverTimeOffset\s*:\s*(\d+)\s*-\s*Math\.floor\(Date\.now\(\)\s*/\s*1000\)\s*(?=,|\Z)", source)
            if not server_time:
                continue
            values = {"serverTimeOffset": int(server_time.group(1))}
            for key in ("lastBeachTime", "beachInterval"):
                found = re.search(r"\b" + key + r"\s*:\s*(\d+)\s*(?=,|\Z)", source)
                if found:
                    values[key] = int(found.group(1))
            if len(values) != 3:
                continue
            last, interval, server = values["lastBeachTime"], values["beachInterval"], values["serverTimeOffset"]
            if not (server > 0 and 0 <= last <= server and 0 < interval <= 86400):
                continue
            self._stats["beach_due_at"] = time.time() + max(0, last + interval - server) + 15
            self._stats["beach_cooldown_refreshed"] = True
            self._stats["beach_needs_sync"] = False
            self._stats["beach_due_source"] = "站点初始化时间（服务端校时）"
            return

    def __get_site_cookie(self):
        site_cookie = ""
        try:
            site_oper = SiteOper()
            site = site_oper.get_by_domain(self.SITE_DOMAIN)
            ua = getattr(site, "ua", None) if site else None
            self._user_agent = ua.strip() if isinstance(ua, str) and ua.strip() else self.USER_AGENT
            if site and site.cookie:
                site_cookie = site.cookie
        except Exception as e:
            logger.error(f"获取站点 Cookie 异常：{e.__class__.__name__}")
        return site_cookie

    @staticmethod
    def __cookie_to_dict(cookie: str) -> Dict[str, str]:
        if "\r" in (cookie or "") or "\n" in (cookie or ""):
            raise ValueError("Cookie 包含非法换行符")
        cookies = {}
        for item in (cookie or "").split(";"):
            if "=" not in item:
                continue
            key, value = item.split("=", 1)
            key = key.strip()
            if key:
                cookies[key] = value.strip()
        return cookies

    @staticmethod
    def __safe_int(value: Any, default: int, min_value: int = None) -> int:
        try:
            result = int(value) if value is not None else default
        except (ValueError, TypeError, OverflowError):
            result = default
        if min_value is not None:
            result = max(result, min_value)
        return result

    @staticmethod
    def __new_result(status: str = "running", message: str = "") -> Dict[str, Any]:
        return {
            "status": status,
            "message": message,
            "timestamp": time.time()
        }

    def __finish_task(self, result: Dict[str, Any], notify: bool = True):
        """无论成功、失败或鉴权失效，都更新可见的最后结果。"""
        self._update_stats()
        if self._notify and notify:
            try:
                self.__send_notification(result)
            except Exception:
                logger.exception("发送思齐收垃圾通知失败")
    def _update_stats(self):
        try:
            self.update_config({
                "enabled": self._enabled,
                "auto_brick": self._auto_brick,
                "auto_craft": self._auto_craft,
                "craft_quantity": self._craft_quantity,
                "craft_until_exhausted": self._craft_until_exhausted,
                "auto_exchange": self._auto_exchange,
                "exchange_quantity": self._exchange_quantity,
                "exchange_cron": self._exchange_cron,
                "brick_cron": self._brick_cron,
                "brick_retry_limit": self._brick_retry_limit,
                "cookie": self._cookie,
                "schedule_mode": self._schedule_mode,
                "cron": self._cron,
                "interval_minutes": self._interval_minutes,
                "notify": self._notify,
                "run_once": False,
                "stats": self._stats,
                "inventory": self._inventory
            })
        except Exception as e:
            logger.error(f"更新统计数据失败：{e.__class__.__name__}")

    def __send_notification(self, result: Dict[str, Any]):
        title = "🏖️【思齐自动收垃圾插件】"
        status_map = {
            "completed": "✅ 全部完成",
            "partial": "⚠️ 部分成功",
            "cancelled": "⏹ 已停止",
            "failed": "❌ 失败",
            "auth_failed": "🔐 认证失败",
            "error": "💥 异常"
        }
        status_text = status_map.get(result.get("status"), result.get("status", "未知"))
        text = f"状态：{status_text}\n消息：{result.get('message')}"

        if result.get("data"):
            data = result["data"]
            if data.get("trash"):
                text += f"\n\n🗑️ 收集垃圾：{data['trash']} 个"
            if data.get("total_count"):
                text += f"\n📦 当前物品总数：{data['total_count']:,} 个"
            if data.get("exchange"):
                exchange = data["exchange"]
                text += f"\n💰 卖出魔丸：{exchange.get('quantity', 0)} 颗，获得 {exchange.get('points_gained', 0)} 魔力"

        total_count = sum(item.get("count", 0) for item in self._inventory.values())
        text += f"\n\n📊 物品种类：{len(self._inventory)} 种"
        text += f"\n📦 物品总数：{total_count:,} 个"
        if self._schedule_mode == "auto":
            text += f"\n🏖️ 沙滩下次执行时间：{self.__due_text('beach_due_at', compact=True)}"
        if self._auto_brick and (self._schedule_mode == "auto" or self._brick_cron):
            text += f"\n🧱 搬砖下次执行时间：{self.__due_text('brick_due_at', compact=True)}"
        if self._auto_exchange:
            text += f"\n💰 卖魔丸下次执行时间：{self.__exchange_next_text()}"

        self.post_message(
            mtype=NotificationType.Plugin,
            title=title,
            text=text
        )
