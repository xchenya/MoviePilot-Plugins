"""使用 MoviePilot v3 原生组件渲染礼盒和配置页面。"""

from .site import GIFT_COUNT, PAGE_URL

_STATUS_TEXT = {
    "unknown": "等待核验今日礼盒",
    "claimed": "今日礼盒已打开",
    "available": "今日礼盒可领取",
    "expired": "今日礼盒已过期",
    "locked": "今日礼盒待解锁",
    "outside": "当前不在活动期",
    "unconfigured": "请先配置 Cookie",
}
_DOOR_TEXT = {
    "claimed": "已打开",
    "available": "可领取",
    "expired": "已过期",
    "locked": "待解锁",
    "unknown": "待核验",
}
_DOOR_ICONS = {"claimed": "mdi-check-circle-outline", "available": "mdi-gift-outline"}


def _node(component, text=None, *, props=None, content=None):
    node = {"component": component}
    if text is not None:
        node["text"] = text
    if props is not None:
        node["props"] = props
    if content is not None:
        node["content"] = content
    return node


def _panel(*content):
    return _node(
        "VCard",
        props={"class": "frds-card", "variant": "flat"},
        content=list(content),
    )


def _icon(name, size=18):
    return _node("VIcon", name, props={"size": size, "aria-hidden": "true"})


def _metric(label, value, *, icon, tone="time", unit=None, detail=None):
    reading = [_node("span", value)]
    if unit:
        reading.append(_node("span", unit, props={"class": "frds-metric-unit"}))
    definition = [_node("span", props={"class": "frds-metric-reading"}, content=reading)]
    if detail:
        definition.append(_node("span", detail, props={"class": "frds-metric-detail"}))
    return _node("div", props={"class": f"frds-metric frds-metric--{tone}"}, content=[
        _node("dt", props={"class": "frds-metric-label"}, content=[
            _node("span", label),
            _node("span", props={"class": "frds-metric-icon"}, content=[_icon(icon)]),
        ]),
        _node("dd", props={"class": "frds-metric-definition"}, content=definition),
    ])


def _metrics(state):
    today_reward = state.get("reward")
    has_today_reward = isinstance(today_reward, int)
    likes = state.get("likes")
    total_reward = state.get("total_reward")
    missing = state.get("unverified_reward_days", 0)
    total_detail = []
    if total_reward is not None:
        total_detail.append(f"本期已统计 {state['reward_days']} 天")
    if missing:
        total_detail.append(f"{missing} 天奖励待核验")

    return _node("dl", props={"class": "frds-metrics", "aria-label": "礼盒统计"}, content=[
        _metric(
            "今日奖励", f"+{today_reward:,}" if has_today_reward else "—",
            icon="mdi-gift-open-outline", tone="reward", unit="魔力" if has_today_reward else None,
            detail=f"{likes:,} 人点赞" if isinstance(likes, int) else None,
        ),
        _metric(
            "累计获得魔力", f"{total_reward:,}" if total_reward is not None else "—",
            icon="mdi-chart-line", tone="total", unit="魔力" if total_reward is not None else None,
            detail=" · ".join(total_detail) or "刷新后统计",
        ),
        _metric("上次成功领取", state.get("last_success_at") or "—", icon="mdi-clock-check-outline"),
        _metric("最新核验时间", state.get("checked_at") or "—", icon="mdi-sync"),
    ])


def _reward(value):
    return f"+{value:,} 魔力" if isinstance(value, int) else "—"


def _action(text, icon, path, *, primary=False, disabled=False):
    node = _node(
        "VBtn",
        text,
        props={
            "prependIcon": icon,
            "class": "frds-action frds-action--primary" if primary else "frds-action",
            "color": "",
            "variant": "flat" if primary else "outlined",
            "disabled": disabled,
            "rounded": "lg",
        },
    )
    if not disabled:
        node["events"] = {"click": {"api": path, "method": "POST", "params": {}}}
    return node


def _hero(state, status, plugin_id):
    """把活动倒数与当天操作放在日历上方。"""
    countdown = []
    if state.get("countdown"):
        days, hours = divmod(state["countdown"] // 3600, 24)
        countdown = [_node("div", props={"class": "frds-countdown"}, content=[
            _node("span", "距离圣诞节"),
            _node("strong", f"{days} 天 {hours} 小时"),
        ])]

    action_path = f"plugin/{plugin_id}"
    actions = []
    if status == "available":
        blocked = state.get("can_claim") is False
        actions.append(_action(
            "领取今日礼盒", "mdi-gift-outline", f"{action_path}/claim", primary=True, disabled=blocked,
        ))
        if blocked:
            actions.append(_node("VBtn", "打开活动页", props={
                "class": "frds-action",
                "color": "",
                "href": f"{PAGE_URL}#christmas-calendar",
                "target": "_blank",
                "rel": "noopener noreferrer",
                "appendIcon": "mdi-open-in-new",
                "variant": "outlined",
            }))
    actions.append(_action("刷新状态", "mdi-refresh", f"{action_path}/refresh"))
    return _panel(
        _node("section", props={"class": "frds-hero", "aria-label": "圣诞活动概览"}, content=[
            _node("div", props={"class": "frds-hero-main"}, content=[
                _node("div", props={"class": "frds-heading"}, content=[
                    _node("span", props={"class": "frds-heading-icon"}, content=[_icon("mdi-gift-outline", 25)]),
                    _node("div", content=[
                        _node("h2", "圣诞倒数日历"),
                        _node("p", f"{state['today']} · 北京时间"),
                    ]),
                ]),
                _node("div", props={"class": "frds-hero-actions"}, content=[
                    _node("span", _STATUS_TEXT[status], props={
                        "class": f"frds-overview-status frds-overview-status--{status}",
                    }),
                    _node("div", props={"class": "frds-hero-buttons"}, content=actions),
                ]),
            ]),
            *countdown,
        ]),
        _metrics(state),
    )


def _gift_tile(day, gift, state, plugin_id):
    """渲染日期格，已领取的礼盒可以回看。"""
    gift_date = f"{state['year']}-12-{day:02d}"
    today = state["today"] == gift_date
    status = state["status"] if today else gift.get("status", "locked" if state["today"] < gift_date else "unknown")
    status = status if status in _DOOR_TEXT else "unknown"
    viewable = status == "claimed" and gift.get("viewable")
    claimable = today and status == "available" and state.get("can_claim")
    path = f"plugin/{plugin_id}/gift/{day}" if viewable else f"plugin/{plugin_id}/claim"
    clickable = viewable or claimable
    icon = _DOOR_ICONS.get(status)
    details = []
    if status == "claimed":
        reward = gift.get("reward")
        if isinstance(reward, int):
            details.append(_node("span", props={"class": "frds-door-reward"}, content=[
                _node("span", f"+{reward:,}"), _node("span", "魔力"),
            ]))
        if isinstance(gift.get("likes"), int):
            details.append(_node("span", f"{gift['likes']:,} 人点赞", props={"class": "frds-door-likes"}))
    tile = _node("VBtn" if clickable else "div", props={
        "data-gift-day": day,
        "aria-current": "date" if today else None,
        "aria-label": f"12 月 {day} 日，{_DOOR_TEXT[status]}",
        "class": f"frds-door frds-door--{status}",
        **({"variant": "text"} if clickable else {}),
    }, content=[_node("span", props={"class": "frds-door-body"}, content=[
        _node("span", props={"class": "frds-door-date"}, content=[
            _node("span", f"{day:02d}"),
            *([_icon(icon, 15)] if icon else []),
        ]),
        _node("span", _DOOR_TEXT[status], props={"class": "frds-door-status"}),
        *details,
    ])])
    if clickable:
        tile["events"] = {"click": {"api": path, "method": "POST", "params": {}}}
    return tile


def _calendar(state, plugin_id):
    """用自适应网格呈现 24 天，未核验的日期显示待核验。"""
    gifts = {entry["day"]: entry for entry in (state.get("calendar") or [])}
    opened = state.get("opened")
    total = state.get("total") or GIFT_COUNT
    progress = f"{opened} / {total}" if isinstance(opened, int) else f"— / {total}"
    progress_bar = []
    if isinstance(opened, int):
        progress_bar = [_node("VProgressLinear", props={
            "modelValue": opened, "max": total, "height": 6, "rounded": True,
            "class": "frds-calendar-progress", "aria-label": "礼盒开启进度",
        })]
    return _panel(_node("section", props={"class": "frds-section", "aria-label": "十二月礼盒"}, content=[
        _node("div", props={"class": "frds-section-header"}, content=[
            _node("h3", "十二月礼盒"),
            _node("div", props={"class": "frds-progress-label"}, content=[
                _node("span", "已打开"), _node("strong", progress),
            ]),
        ]),
        *progress_bar,
        _node("ol", props={"class": "frds-days"}, content=[
            _node("li", content=[_gift_tile(day, gifts.get(day, {}), state, plugin_id)])
            for day in range(1, GIFT_COUNT + 1)
        ]),
    ]))


def _history(records):
    rows = []
    if not records:
        rows.append(_node("div", "暂无领取记录", props={"class": "text-body-2 text-medium-emphasis py-4"}))
    for record in records:
        detail = record.get("claimed_at") or "领取时间未知"
        if not record.get("claimed_at") and record.get("source") == "site":
            detail = "站点已核验，领取时间未知"
        rows.append(
            _node(
                "div",
                props={"class": "frds-history-row"},
                content=[
                    _node(
                        "div",
                        content=[
                            _node("div", record.get("date") or "—", props={"class": "text-body-2 font-weight-medium"}),
                            _node("div", detail, props={"class": "text-caption text-medium-emphasis"}),
                        ],
                    ),
                    _node(
                        "VChip",
                        _reward(record.get("reward")),
                        props={"size": "small", "variant": "tonal", "class": "frds-reward-chip"},
                    ),
                ],
            )
        )
    return _panel(
        _node(
            "section",
            props={"class": "frds-section", "aria-label": "最近领取记录"},
            content=[
                _node("div", props={"class": "frds-section-header"}, content=[_node("h3", "最近领取记录")]),
                *rows,
            ],
        )
    )


def make_page(state, plugin_id="KeepFrdsChristmas"):
    """渲染礼盒状态、核验操作和领取记录。"""
    status = state.get("status")
    if status not in _STATUS_TEXT:
        status = "unknown"

    content = []
    banner = "\n".join(filter(None, (state.get("error"), state.get("notice"))))
    if banner:
        content.append(
            _node(
                "VAlert",
                banner,
                props={
                    "type": "warning" if state.get("error") else "info",
                    "variant": "tonal",
                    "density": "compact",
                    "rounded": "lg",
                    "style": {"whiteSpace": "pre-line"},
                },
            )
        )
    content.extend([_hero(state, status, plugin_id), _calendar(state, plugin_id), _history(state.get("history") or [])])
    return [_node("div", props={"class": "frds-dashboard"}, content=content)]


def _field(component, model, label, **props):
    return _node(component, props={"model": model, "label": label, "density": "compact", **props})


def _option(cols, *fields):
    return _node("VCol", props=cols, content=list(fields))


def make_form():
    """渲染定时任务和 Cookie 来源的设置项。"""
    grid = {"cols": 12, "md": 6}
    show_custom = "cookie_source === 'custom'"
    return [
        _node(
            "VRow",
            props={"dense": True},
            content=[
                _option(
                    {"cols": 12},
                    _field(
                        "VSelect",
                        "cookie_source",
                        "Cookie 来源",
                        items=[
                            {"title": "使用 MoviePilot 站点 Cookie", "value": "site"},
                            {"title": "使用自定义 Cookie", "value": "custom"},
                        ],
                        hideDetails=True,
                    ),
                ),
                _option(
                    {"cols": 12, "show": show_custom},
                    _field(
                        "VTextField",
                        "custom_cookie",
                        "自定义 Cookie",
                        type="password",
                        autocomplete="new-password",
                        hint="留空保留已保存的 Cookie",
                        persistentHint=True,
                    ),
                    _field("VSwitch", "clear_cookie", "清除已保存的 Cookie", hideDetails=True, color="warning"),
                ),
                _option(
                    grid,
                    _field(
                        "VTextField",
                        "cron",
                        "自动领取时间",
                        hint="北京时间，Cron 格式",
                        persistentHint=True,
                        placeholder="12 8 * * *",
                    ),
                ),
                _option(grid, _field("VSwitch", "enabled", "自动领取", hideDetails=True, color="primary")),
                _option(grid, _field(
                    "VSwitch", "run_once", "保存后运行一次", color="primary",
                    hint="保存后核验并领取当天礼盒，开关自动复位。", persistentHint=True,
                )),
                _option(grid, _field("VSwitch", "use_proxy", "使用 MoviePilot 代理", hideDetails=True, color="primary")),
                _option(grid, _field("VSwitch", "notify", "领取成功后通知", hideDetails=True, color="primary")),
            ],
        )
    ]
