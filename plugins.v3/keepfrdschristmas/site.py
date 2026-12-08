"""Read and open the daily KEEPFRDS Christmas calendar door."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import httpx
from lxml import etree, html

SITE_HOST = "pt.keepfrds.com"
SITE_ORIGIN = f"https://{SITE_HOST}"
PAGE_PATH = "/christmas.php"
PAGE_URL = SITE_ORIGIN + PAGE_PATH
BEIJING = ZoneInfo("Asia/Shanghai")
GIFT_COUNT = 24
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
CONTROL_CHAR = re.compile(r"[\x00-\x1f\x7f-\x9f]")
WELCOME_TEXT = re.compile(r"(?:欢迎回来|歡迎回來|welcome\s+back)", re.I)
CLAIM_TEXT = re.compile(
    r"(?:待打开|可打开|可领取|(?:点此|点击|点我|立即)(?:打开|开启|领取|拆开)|"
    r"(?:打开|开启|拆开|领取)(?:今日|今天|当天)?(?:的)?礼盒|"
    r"^(?:\d{1,2}\s+)?(?:打开|领取|开盒|开礼盒|开启|拆开)$)"
)
NON_CLAIM_TEXT = re.compile(r"已打开|已领取|已过期|待解锁|未开放|回看|查看|点赞|补领")


class SiteError(Exception):
    """The site could not safely provide the requested information or action."""


class ClaimUnverified(SiteError):
    """A claim request was attempted and its outcome could not be verified."""

    def __init__(self, message, state=None):
        super().__init__(message)
        self.state = state


@dataclass(frozen=True)
class _SiteForm:
    method: str
    url: str
    fields: tuple[tuple[str, str], ...]


def _site_time(now: datetime) -> datetime:
    if now.tzinfo is None:
        return now.replace(tzinfo=BEIJING)
    return now.astimezone(BEIJING)


def _plain(node) -> str:
    return " ".join(unicodedata.normalize("NFKC", " ".join(node.itertext())).split())


def _with_class(node, classname, path=".//*"):
    return node.xpath(
        f"{path}[contains(concat(' ', normalize-space(@class), ' '), concat(' ', $name, ' '))]",
        name=classname,
    )


def _page_account(root):
    def user_id(anchor):
        try:
            link = urlsplit(urljoin(PAGE_URL, anchor.get("href", "")))
        except ValueError:
            return None
        if link.netloc.lower() != SITE_HOST or link.path != "/userdetails.php":
            return None
        ids = parse_qs(link.query).get("id", [])
        if len(ids) == 1 and re.fullmatch(r"[1-9][0-9]{0,15}", ids[0]):
            return ids[0]
        return None

    header_users = {
        uid for link in root.xpath('//*[@id="info_block" or @id="username"]//a[@href]')
        if (uid := user_id(link))
    }
    if len(header_users) == 1:
        return header_users.pop()

    # NexusPHP also renders the signed-in user's link immediately after "欢迎回来".
    welcome_users = set()
    for link in root.xpath('//a[contains(@href, "userdetails.php")]'):
        uid = user_id(link)
        preceding_text = link.xpath("preceding-sibling::text()[1]")
        parent = link.getparent()
        if parent is not None and not link.xpath("preceding-sibling::*"):
            preceding_text += parent.xpath("preceding-sibling::text()[1]")
        if uid and any(WELCOME_TEXT.search(value) for value in preceding_text):
            welcome_users.add(uid)
    if len(welcome_users) == 1:
        return welcome_users.pop()
    return None


def _number(text, pattern):
    match = re.search(pattern, text)
    if not match:
        return None
    return int(match[1].replace(",", ""))


def _door_state(door, label):
    classes = set(door.get("class", "").split())
    if re.search(r"已打开|已领取", label):
        return "claimed"
    if "christmas-door-expired" in classes or "已过期" in label:
        return "expired"
    if "christmas-door-locked" in classes or "待解锁" in label or "未开放" in label:
        return "locked"
    if "christmas-door-today" in classes:
        return "available"
    return "unknown"


def _submit_label(control):
    label = _plain(control) or control.get("value", "")
    return " ".join(filter(None, (label, control.get("aria-label"), control.get("title"))))


def _claim_form(door, face, today):
    forms = [door] if door.tag == "form" else door.xpath(".//form")
    if len(forms) != 1:
        return None
    form = forms[0]
    dates = face.xpath(".//time/@datetime")
    if dates and dates != [today.isoformat()]:
        return None
    date_button = (
        bool(dates) and face.tag == "button"
        and (face.get("name"), face.get("value")) == ("action", "open")
    )
    options = []
    controls = form.xpath(".//input | .//button | .//select | .//textarea")
    for control in controls:
        kind = control.get("type", "submit" if control.tag == "button" else "text").lower()
        if kind != "submit" or control.get("disabled") is not None:
            continue
        # The site's date button also displays a like count as part of its label.
        if date_button and control is face:
            options.append(control)
            continue
        label = _submit_label(control)
        if CLAIM_TEXT.search(label) and not NON_CLAIM_TEXT.search(label):
            options.append(control)
    if len(options) != 1:
        return None
    submit = options[0]
    if face is not submit and face not in submit.iterancestors() and submit not in face.iterancestors():
        return None
    submission = _form_submission(form, submit, today.day)
    if submission and (not date_button or submission.method == "POST"):
        return submission
    return None


def _form_submission(form, submit, day):
    method = (submit.get("formmethod") or form.get("method", "get")).strip().upper()
    encoding = submit.get("formenctype") or form.get("enctype", "application/x-www-form-urlencoded")
    if method not in {"GET", "POST"}:
        return None
    if encoding.lower() != "application/x-www-form-urlencoded":
        return None
    try:
        action = urlsplit(urljoin(PAGE_URL, submit.get("formaction") or form.get("action", "")))
    except ValueError:
        return None
    if action.scheme != "https" or action.netloc.lower() != SITE_HOST or action.path != PAGE_PATH:
        return None

    fields = []
    for control in form.xpath(".//input | .//button | .//select | .//textarea"):
        name = control.get("name")
        if control.get("disabled") is not None or not name:
            continue
        if control is submit:
            fields.append((name, control.get("value", "")))
        elif control.tag == "input" and control.get("type", "").lower() == "hidden":
            fields.append((name, control.get("value", "")))
        elif control.tag == "input" and control.get("type", "").lower() == "submit":
            continue
        elif control.tag != "button":
            # An unsupported form might ask for human input.
            return None
    day_values = [value for name, value in fields if name == "day"]
    if method == "POST":
        day_values.extend(parse_qs(action.query).get("day", []))
    if len(day_values) > 1 or any(
        value.isascii() and value.isdigit() and value.lstrip("0") != str(day)
        for value in day_values
    ):
        return None

    if method == "GET" and not fields:
        return None
    query = action.query if method == "POST" else ""
    target = urlunsplit((action.scheme, action.netloc, action.path, query, ""))
    return _SiteForm(method=method, url=target, fields=tuple(fields))


def _note_link(door, day):
    """只识别站点已领取礼盒的只读详情入口。"""
    if door.tag != "form" or door.get("method", "get").strip().lower() != "get":
        return False
    try:
        action = urlsplit(urljoin(PAGE_URL, door.get("action", "")))
    except ValueError:
        return False
    if (action.scheme, action.netloc.lower(), action.path, action.query, action.fragment) != (
        "https", SITE_HOST, PAGE_PATH, "", "christmas-note"
    ):
        return False
    values = door.xpath('.//input[@type="hidden" and @name="day"]/@value')
    return values in ([str(day)], [f"{day:02d}"])


def _document(markup):
    """解析站点 HTML 并统一报告无法读取的响应。"""
    try:
        return html.fromstring(markup)
    except (etree.ParserError, ValueError):
        raise SiteError("站点返回了无法读取的活动页面。") from None


def _parse_page(markup, now):
    root = _document(markup)
    calendars = root.xpath('//*[@id="christmas-calendar"]')
    uid = _page_account(root)
    if not uid:
        if root.xpath('//form[contains(@action, "login")] | //input[@type="password"]'):
            raise SiteError("站点要求登录，请检查当前 Cookie。")
        raise SiteError("未能确认当前站点账号，请检查 Cookie 或站点响应。")
    if len(calendars) != 1:
        raise SiteError("当前页面未显示可识别的圣诞礼盒活动。")

    calendar = calendars[0]
    event = root.xpath('//*[@id="christmas"]')
    date_match = re.search(r"\b(20[0-9]{2})\s*年\s*12\s*月\s*25\s*日", _plain(event[0] if event else root))
    progress = _with_class(calendar, "christmas-progress")
    progress_match = re.search(r"已打开\s*([0-9]+)\s*/\s*([0-9]+)", _plain(progress[0])) if progress else None
    if not date_match or not progress_match:
        raise SiteError("未能核验活动年份或礼盒进度。")
    year = int(date_match[1])
    opened, total = map(int, progress_match.groups())
    if total != GIFT_COUNT or not 0 <= opened <= total:
        raise SiteError("站点返回了无法识别的礼盒进度。")

    doors = {}
    for door in _with_class(calendar, "christmas-door"):
        faces = _with_class(door, "christmas-door-face")
        if len(faces) != 1:
            continue
        face = faces[0]
        label = _plain(face)
        match = re.match(r"([0-9]{1,2})(?![0-9])", label)
        if not match:
            continue
        day = int(match[1])
        if day in doors or not 1 <= day <= total:
            raise SiteError("站点返回了无法识别的礼盒日期。")
        status = _door_state(door, label)
        doors[day] = {
            "day": day,
            "status": status,
            "reward": _number(label, r"\+\s*([0-9][0-9,]*)\s*魔力"),
            "likes": _number(label, r"(?<![0-9,])([0-9][0-9,]*)\s*人点赞"),
            "viewable": status == "claimed" and _note_link(door, day),
            "door": door,
            "face": face,
        }
    history = [
        {"day": day, "reward": entry["reward"]}
        for day, entry in sorted(doors.items(), reverse=True)
        if entry["status"] == "claimed"
    ]

    local = _site_time(now)
    snapshot = {
        "uid": uid, "year": year, "day": local.day, "opened": opened, "total": total,
        "status": "outside", "reward": None, "likes": None, "can_claim": False,
        "site_history": history,
        "calendar": [
            {key: entry[key] for key in ("day", "status", "reward", "likes", "viewable")}
            for _, entry in sorted(doors.items())
        ],
    }
    if local.year != year or local.month != 12 or local.day > total:
        return snapshot, None
    entry = doors.get(local.day)
    if not entry or entry["status"] == "unknown":
        raise SiteError("站点未显示可识别的今日礼盒状态。")

    status = entry["status"]
    candidate = _claim_form(entry["door"], entry["face"], local.date()) if status == "available" else None
    snapshot.update(status=status, reward=entry["reward"], likes=entry["likes"], can_claim=candidate is not None)
    return snapshot, candidate


def _like_submission(button, day, year):
    forms = button.xpath("ancestor::form[1]")
    if not forms or button.get("type", "submit").lower() != "submit" or "disabled" in button.attrib:
        return None
    submission = _form_submission(forms[0], button, day)
    if not submission or (submission.method, submission.url) != ("POST", PAGE_URL):
        return None
    fields = dict(submission.fields)
    if len(submission.fields) != 4 or set(fields) != {"action", "day", "season_year", "csrf_token"}:
        return None
    if (fields["day"] not in (str(day), f"{day:02d}") or fields["season_year"] != str(year)
            or not fields["csrf_token"].strip()):
        return None
    return submission


def _parse_note(markup, uid, day, year):
    """分开返回可展示的礼盒数据和仅供当前会话使用的点赞表单。"""
    root = _document(markup)
    notes = root.xpath('//*[@id="christmas-note"]')
    if _page_account(root) != uid or len(notes) != 1:
        raise SiteError("站点未返回当前账号的礼盒详情。")
    note = notes[0]
    titles = note.xpath('.//*[@id="christmas-note-title"]')
    if not titles or not re.fullmatch(rf"12\s*月\s*0?{day}\s*日\s*礼盒", _plain(titles[0])):
        raise SiteError("站点返回的礼盒日期与所选日期不符。")
    formulas = _with_class(note, "christmas-reward-formula")
    prompts = _with_class(note, "christmas-prompt")
    rewards = _with_class(note, "christmas-reward")
    like_buttons = note.xpath('.//button[@name="action" and (@value="like" or @value="unlike")]')
    liked = None
    form = None
    if len(like_buttons) == 1:
        button = like_buttons[0]
        pressed = button.get("aria-pressed")
        if (pressed, button.get("value")) in {("false", "like"), ("true", "unlike")}:
            liked = pressed == "true"
            form = _like_submission(button, day, year)
    details = {
        "day": day,
        "formula": _plain(formulas[0])[:512] if formulas else "",
        "prompt": "".join(prompts[0].itertext()).strip()[:4000] if prompts else "",
        "reward": _number(_plain(rewards[0]), r"已领取\s*([\d,]+)\s*魔力") if rewards else None,
        "likes": _number(" ".join(_plain(button) for button in like_buttons), r"点赞\s*[·・]\s*([\d,]+)\s*人"),
        "liked": liked,
        "can_like": form is not None,
    }
    return details, form


def _https_proxy(proxies):
    if isinstance(proxies, str):
        return proxies or None
    if isinstance(proxies, dict):
        keys = ("https://", "https", "all://", "all")
        return next((proxies[key] for key in keys if proxies.get(key)), None)
    return None


def _login_redirect(response):
    try:
        path = urlsplit(response.headers.get("location", "")).path
    except ValueError:
        return False
    return path.rsplit("/", 1)[-1].lower() in {"login.php", "takelogin.php", "login"}


class SiteClient:
    """Keep the Cookie, form fields and account identity inside one HTTPS session."""

    def __init__(self, cookie, user_agent="", proxies=None, *, clock=None):
        if not isinstance(cookie, str) or not cookie.isascii() or CONTROL_CHAR.search(cookie):
            raise SiteError("请检查站点 Cookie 配置。")
        cookie = re.sub(r"^ *cookie: *", "", cookie, count=1, flags=re.I).strip()
        cookies = httpx.Cookies()
        for segment in cookie.split(";"):
            if not segment.strip():
                continue
            name, separator, value = segment.strip().partition("=")
            if not separator or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9a-zA-Z-]+", name):
                raise SiteError("请检查站点 Cookie 配置。")
            cookies.set(name, value.strip(), domain=SITE_HOST, path="/")
        if not cookies:
            raise SiteError("请检查站点 Cookie 配置。")
        user_agent = user_agent or DEFAULT_USER_AGENT
        if not isinstance(user_agent, str) or not user_agent.isascii() or CONTROL_CHAR.search(user_agent):
            raise SiteError("请检查 User-Agent 配置。")
        try:
            self._client = httpx.Client(
                cookies=cookies,
                headers={
                    "User-Agent": user_agent,
                    "Accept": "text/html,application/xhtml+xml",
                    "Cache-Control": "no-cache",
                },
                timeout=httpx.Timeout(15, connect=8),
                proxy=_https_proxy(proxies),
                follow_redirects=False,
                trust_env=False,
            )
        except (ValueError, UnicodeError, ImportError, httpx.InvalidURL):
            raise SiteError("请检查请求代理或 User-Agent 配置。") from None
        self._pending = None
        self._attempts = set()
        self._clock = clock or (lambda: datetime.now(BEIJING))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def close(self):
        self._client.close()

    def _get_page(self, params=None):
        """通过同站 GET 读取日历或已领取礼盒。"""
        try:
            response = self._client.get(PAGE_URL, params=params)
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
            raise SiteError("读取礼盒页面失败，请检查网络和代理。") from None
        if response.status_code == 401 or _login_redirect(response):
            raise SiteError("站点要求登录，请检查当前 Cookie。")
        if not response.is_success:
            raise SiteError(f"站点读取未成功（HTTP {response.status_code}）。")
        return response.text

    def read(self, now: datetime) -> dict:
        """解析北京时间当天的礼盒，并保留整月已核验状态。"""
        self._pending = None
        snapshot, form = _parse_page(self._get_page(), now)
        if form:
            self._pending = (snapshot["uid"], snapshot["year"], snapshot["day"]), form
        return snapshot

    def read_note(self, precheck: dict, day: int, now: datetime) -> dict:
        """只打开本次日历中已领取的详情入口。"""
        return self._read_gift(precheck, day, now)[0]

    def _read_gift(self, precheck, day, now):
        entry = next((item for item in precheck["calendar"] if item["day"] == day), None)
        local = _site_time(now)
        if local.month != 12 or local.year != precheck["year"] or not entry or not entry["viewable"]:
            raise SiteError("此日期尚无可回看的礼盒。")
        note, form = _parse_note(self._get_page({"day": day}), precheck["uid"], day, precheck["year"])
        for field in ("reward", "likes"):
            if note[field] is None:
                note[field] = entry[field]
        return note, form

    def set_like(self, precheck: dict, day: int, now: datetime, liked: bool) -> dict:
        """读取站点当前状态，按目标点赞状态提交一次，随后重新核验。"""
        note, form = self._read_gift(precheck, day, now)
        if note["liked"] is liked:
            return note
        if form is None:
            raise SiteError("站点当前没有可用的点赞按钮。")
        local = _site_time(self._clock())
        if (local.year, local.month) != (precheck["year"], 12):
            raise SiteError("活动日期已变化，请刷新礼盒。")
        try:
            self._post_form(form, referer=f"{PAGE_URL}?day={day}")
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
            # The server may have accepted the submission before the connection failed.
            pass
        try:
            verified, _ = self._read_gift(precheck, day, self._clock())
        except SiteError:
            raise SiteError("暂时无法核验点赞状态，请刷新礼盒后确认。") from None
        if verified["liked"] is not liked:
            raise SiteError("站点尚未确认点赞状态，请刷新礼盒后确认。")
        return verified

    def _post_form(self, form, referer=PAGE_URL):
        return self._client.post(
            form.url,
            content=urlencode(form.fields).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Origin": SITE_ORIGIN, "Referer": referer},
        )

    def claim(self, precheck: dict, now: datetime) -> dict:
        identity = (precheck["uid"], precheck["year"], precheck["day"])
        local = _site_time(now)
        if precheck["status"] == "claimed":
            return precheck
        if precheck["status"] != "available" or local.month != 12 or (local.year, local.day) != identity[1:]:
            raise SiteError("当前日期没有可领取的礼盒。")
        if _site_time(self._clock()).date() != local.date():
            raise SiteError("北京时间日期已变化，请刷新状态。")
        if not self._pending or self._pending[0] != identity or not precheck.get("can_claim"):
            raise SiteError("站点未提供可识别的今日礼盒领取表单，请在站点手动领取。")
        if identity in self._attempts:
            raise SiteError("本次会话已尝试领取，需先核验站点结果。")
        form = self._pending[1]
        self._pending = None
        self._attempts.add(identity)
        try:
            if form.method == "POST":
                self._post_form(form)
            else:
                self._client.get(form.url, params=form.fields, headers={"Referer": PAGE_URL})
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
            # The server might have received the request before the connection failed.
            pass

        try:
            verification = self.read(self._clock())
        except SiteError:
            raise ClaimUnverified("已提交领取请求，暂时无法核验结果。") from None
        if (verification["uid"], verification["year"], verification["day"]) != identity:
            raise ClaimUnverified("核验时站点账号或活动日期发生变化，请刷新状态。")
        if verification["status"] != "claimed":
            raise ClaimUnverified("已提交领取请求，站点暂未显示礼盒已打开。", verification)
        return verification
