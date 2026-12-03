"""GameGamePT's wheel page and the single-draw request used by its frontend."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
from lxml import etree, html

DOMAINS = ("www.gamegamept.com", "gamegamept.com")
ORIGIN = f"https://{DOMAINS[0]}"
PAGE_URL = f"{ORIGIN}/luckywheel.php"
DRAW_URL = f"{PAGE_URL}?action=spin"
TIMEOUT = (10, 25)
AMOUNT = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
OPEN_SPIN = re.compile(r"""\.open\(\s*(['"])POST\1\s*,\s*(['"])luckywheel\.php\?action=spin\2\s*,""")
EMPTY_BODY = re.compile(r"""\.send\(\s*(['"])\1\s*\)""")


class SiteError(Exception):
    """A user-facing error that excludes credentials and raw site responses."""


class DrawRejected(SiteError):
    """The site's JSON response explicitly rejected the draw."""


@dataclass(frozen=True)
class HistoryEntry:
    time: str
    prize: str
    cost: Decimal


@dataclass(frozen=True)
class Snapshot:
    uid: str
    balance: Decimal
    price: Decimal
    used: int
    limit: int
    ready: bool
    latest: HistoryEntry | None


def amount(value) -> Decimal:
    """Read a nonnegative amount without rounding the site's G value."""
    text = str(value).strip()
    if len(text) > 32 or not re.fullmatch(AMOUNT, text):
        raise SiteError("魔力或次数的数字格式无效。")
    return Decimal(text.replace(",", ""))


def prize_name(value) -> str:
    """Only plain labels are shown in the native page and notifications."""
    if not isinstance(value, str) or not 1 <= len(value) <= 100 or re.search(r"[<>{}\x00-\x1f\x7f-\x9f]", value):
        raise SiteError("抽奖回执的奖品名称无法识别。")
    label = " ".join(value.split())
    if not label:
        raise SiteError("抽奖回执缺少奖品名称。")
    return label


def _text(node) -> str:
    return " ".join(" ".join(node.itertext()).split())


def _account(document) -> str:
    headers = document.xpath("//*[text()[contains(., '欢迎回来') or contains(., '歡迎回來') "
                             "or contains(., 'Welcome back')]]")
    accounts = set()
    for header in headers:
        found, logout = set(), False
        for anchor in header.xpath(".//a[@href]"):
            try:
                target = urlsplit(urljoin(PAGE_URL, anchor.get("href")))
                local = (target.scheme == "https" and target.hostname in DOMAINS and target.port in (None, 443)
                         and target.username is None and target.password is None)
            except ValueError:
                continue
            if local and target.path == "/logout.php":
                logout = True
                break
            if local and target.path == "/userdetails.php":
                ids = parse_qs(target.query).get("id", [])
                if len(ids) == 1 and re.fullmatch(r"[1-9][0-9]{0,15}", ids[0]):
                    found.add(ids[0])
        if logout and len(found) == 1:
            accounts.update(found)
    if len(accounts) != 1:
        raise SiteError("无法确认 GameGamePT 登录账号，请检查 Cookie 和站点页面。")
    return accounts.pop()


def _latest_record(panel) -> HistoryEntry | None:
    for heading in panel.xpath(".//h3"):
        if _text(heading) != "我的中奖记录":
            continue
        cells = heading.xpath("following-sibling::*[1][self::table]//tr[td][1]/td")
        if len(cells) == 3:
            when, prize, cost = map(_text, cells)
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}", when):
                try:
                    return HistoryEntry(when, prize_name(prize), amount(cost))
                except SiteError:
                    return None
    return None


def parse_page(markup: bytes) -> Snapshot:
    """Validate the logged-in page before allowing a new request."""
    try:
        document = html.fromstring(markup, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    except (ValueError, etree.LxmlError) as exc:
        raise SiteError("无法读取 GameGamePT 转盘页面。") from exc
    uid = _account(document)
    panels = document.xpath("//*[contains(concat(' ', normalize-space(@class), ' '), ' lw-wrap ')]")
    if len(panels) != 1:
        raise SiteError("未找到 GameGamePT 幸运大转盘。")
    panel = panels[0]
    info = panel.xpath(".//*[contains(concat(' ', normalize-space(@class), ' '), ' lw-info ')]")
    buttons = panel.xpath(".//button[@id='lw-spin']")
    if len(info) != 1 or len(buttons) != 1:
        raise SiteError("转盘页面已变化，无法确认余额或抽奖按钮。")
    text = _text(info[0])
    balance = re.search(rf"我的魔力值\s*[:：]\s*({AMOUNT})(?![0-9,.])", text)
    price = re.search(rf"每次消耗\s*[:：]\s*({AMOUNT})\s*魔力值", text)
    quota = re.search(r"今日已抽\s*([0-9]+)\s*/\s*([0-9]+)\s*次", text)
    if not (balance and price and quota):
        raise SiteError("无法确认站点余额、单抽费用或今日用量。")
    scripts = document.xpath("//script[not(@src)]/text()")
    if not any(OPEN_SPIN.search(script) and EMPTY_BODY.search(script) for script in scripts):
        raise SiteError("转盘抽奖请求已变化，请核对站点页面。")
    used, limit = map(int, quota.groups())
    return Snapshot(uid, amount(balance[1]), amount(price[1]), used, limit,
                    "disabled" not in buttons[0].attrib, _latest_record(panel))


def cookie_values(raw: str) -> dict[str, str]:
    """Convert a browser Cookie header to scoped session cookies."""
    raw = raw.strip()
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    result = {}
    for entry in raw.rstrip(";").split(";"):
        name, separator, value = entry.strip().partition("=")
        if (not separator or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_\x60|~-]+", name)
                or not re.fullmatch(r"[\x21-\x7e]*", value) or name in result):
            raise SiteError("GameGamePT Cookie 格式无效，请填写浏览器请求头中的 Cookie。")
        result[name] = value
    return result


class WheelClient:
    """Read current terms and send each draw at most once."""

    def __init__(self, session: requests.Session):
        self.session = session

    def read(self) -> Snapshot:
        try:
            response = self.session.get(PAGE_URL, allow_redirects=False, timeout=TIMEOUT,
                                        headers={"Accept": "text/html", "Cache-Control": "no-cache"})
        except requests.RequestException as exc:
            raise SiteError("读取 GameGamePT 失败，请检查网络或代理。") from exc
        if 300 <= response.status_code < 400 or response.status_code == 401:
            raise SiteError("GameGamePT 要求登录，请更新站点 Cookie。")
        if response.status_code != 200:
            raise SiteError(f"读取 GameGamePT 失败（HTTP {response.status_code}）。")
        if len(response.content) > 4 * 1024 * 1024:
            raise SiteError("GameGamePT 页面超出可解析大小。")
        return parse_page(response.content)

    def draw(self) -> str:
        try:
            response = self.session.post(
                DRAW_URL, data=b"", allow_redirects=False, timeout=TIMEOUT,
                headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded",
                         "X-Requested-With": "XMLHttpRequest", "Origin": ORIGIN, "Referer": PAGE_URL},
            )
            if response.status_code != 200:
                raise SiteError(f"抽奖回执异常（HTTP {response.status_code}），结果待核对。")
            if len(response.content) > 64 * 1024:
                raise SiteError("抽奖回执超出可解析大小，结果待核对。")
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise SiteError("抽奖连接中断或回执无效，结果待核对。") from exc
        if isinstance(payload, dict):
            success = payload.get("success")
            if success is False or type(success) is int and success == 0:
                message = payload.get("message")
                if isinstance(message, str):
                    if re.search(r"余额不足|魔力(?:值)?不足|G值不足", message):
                        raise DrawRejected("站点拒绝抽奖，余额不足。")
                    if re.search(r"(?:今日|每天|每日).*(?:次数|上限|限额)", message):
                        raise DrawRejected("站点拒绝抽奖，今日次数已用完。")
                    raise DrawRejected("站点拒绝抽奖，请查看转盘页面。")
            data = payload.get("data")
            if (success is True or type(success) is int and success == 1) and isinstance(data, dict):
                try:
                    return prize_name(data.get("prize_name"))
                except SiteError as exc:
                    raise SiteError("抽奖回执缺少可识别的奖品，结果待核对。") from exc
        raise SiteError("抽奖回执结构无法识别，结果待核对。")
