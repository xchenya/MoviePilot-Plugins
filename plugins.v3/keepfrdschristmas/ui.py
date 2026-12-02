"""使用 MoviePilot v3 原生组件渲染礼盒和配置页面。"""

from .site import PAGE_URL

_PINE = "#32795f"
_CRANBERRY = "#a43f54"
_LINE = "rgba(var(--v-theme-on-surface), 0.12)"

_STATUS_TEXT = {
    "unknown": "等待核验今日礼盒",
    "claimed": "今日礼盒已打开",
    "available": "今日礼盒可领取",
    "expired": "今日礼盒已过期",
    "locked": "今日礼盒待解锁",
    "outside": "当前不在活动期",
    "unconfigured": "请先配置 Cookie",
}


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
        props={"rounded": "xl", "variant": "outlined", "style": {"borderColor": _LINE}},
        content=list(content),
    )


def _metric(label, value, detail=None):
    content = [
        _node("div", label, props={"class": "text-caption text-medium-emphasis"}),
        _node(
            "div",
            value,
            props={
                "class": "text-body-1 font-weight-medium mt-1",
                "style": {"fontVariantNumeric": "tabular-nums", "overflowWrap": "anywhere"},
            },
        ),
    ]
    if detail:
        content.append(_node("div", detail, props={"class": "text-caption text-medium-emphasis mt-1"}))
    return _node(
        "VCol",
        props={"cols": 12, "md": 4},
        content=[
            _node(
                "div",
                props={
                    "class": "py-3 px-4 rounded-lg h-100",
                    "style": {"background": "rgba(var(--v-theme-on-surface), 0.035)"},
                },
                content=content,
            )
        ],
    )


def _reward(value):
    return f"+{value:,} 魔力" if isinstance(value, int) else "—"


def _action(text, icon, path=None, *, color=None, variant="tonal", disabled=False):
    node = _node(
        "VBtn",
        text,
        props={
            "prependIcon": icon,
            "color": color,
            "variant": variant,
            "disabled": disabled,
            "rounded": "lg",
        },
    )
    if path and not disabled:
        node["events"] = {"click": {"api": path, "method": "POST", "params": {}}}
    return node


def _hero(state, status, plugin_id):
    claimed = status == "claimed"
    available = status == "available"
    accent = _PINE if claimed else _CRANBERRY
    today_detail = f"12 月 {state['day']} 日" if status != "outside" and state.get("day") else None
    opened = state.get("opened")
    total = state.get("total") or 24
    progress = []
    if isinstance(opened, int):
        progress = [
            _node(
                "div",
                f"{opened} / {total}",
                props={
                    "class": "text-body-2 font-weight-medium text-medium-emphasis mb-2",
                    "style": {"fontVariantNumeric": "tabular-nums"},
                },
            ),
            _node(
                "VProgressLinear",
                props={
                    "modelValue": opened,
                    "max": total,
                    "color": _PINE,
                    "bgOpacity": 0.15,
                    "height": 5,
                    "rounded": True,
                    "aria-label": "礼盒开启进度",
                },
            ),
        ]

    heading = [
        _node("div", "今日礼盒状态", props={"class": "text-body-2 text-medium-emphasis"}),
        _node(
            "h2",
            _STATUS_TEXT[status],
            props={
                "class": "font-weight-bold mt-1",
                "style": {"fontSize": "clamp(1.2rem, 3.8vw, 1.65rem)", "lineHeight": 1.3},
            },
        ),
    ]
    if today_detail:
        heading.append(_node("div", today_detail, props={"class": "text-caption text-medium-emphasis mt-1"}))

    action_path = f"plugin/{plugin_id}"
    actions = [_action("刷新状态", "mdi-refresh", f"{action_path}/refresh", variant="outlined")]
    if claimed:
        actions.append(_action("今日礼盒已领取", "mdi-check", disabled=True))
    elif available:
        blocked = state.get("can_claim") is False
        actions.append(
            _action(
                "领取今日礼盒",
                "mdi-gift-outline",
                f"{action_path}/claim",
                color=_CRANBERRY,
                variant="flat",
                disabled=blocked,
            )
        )
        if blocked:
            actions.append(_node("VBtn", "打开活动页", props={
                "href": f"{PAGE_URL}#christmas-calendar",
                "target": "_blank",
                "rel": "noopener noreferrer",
                "appendIcon": "mdi-open-in-new",
                "variant": "text",
            }))

    return _panel(
        _node(
            "div",
            props={
                "class": "pa-4 pa-sm-5",
                "style": {
                    "background": f"linear-gradient(120deg, {accent}15, transparent 75%)",
                    "borderBottom": f"1px solid {_LINE}",
                },
            },
            content=[
                _node(
                    "div",
                    props={"class": "d-flex align-center ga-3"},
                    content=[
                        _node(
                            "VAvatar",
                            props={"size": 46, "color": accent, "variant": "tonal", "rounded": "lg"},
                            content=[
                                _node(
                                    "VIcon",
                                    props={"icon": "mdi-gift-open-outline" if claimed else "mdi-gift-outline"},
                                )
                            ],
                        ),
                        _node("div", content=heading),
                    ],
                ),
                *([_node("div", props={"class": "mt-4"}, content=progress)] if progress else []),
            ],
        ),
        _node(
            "div",
            props={"class": "pa-4 pa-sm-5"},
            content=[
                _node(
                    "VRow",
                    props={"dense": True},
                    content=[
                        _metric(
                            "今日奖励/依据",
                            _reward(state.get("reward")),
                            f"{state['likes']:,} 人点赞" if isinstance(state.get("likes"), int) else None,
                        ),
                        _metric("上次成功领取", state.get("last_success_at") or "—"),
                        _metric("最新核验时间", state.get("checked_at") or "—"),
                    ],
                ),
                _node("div", props={"class": "d-flex flex-wrap ga-2 mt-4"}, content=actions),
            ],
        ),
    )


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
                props={
                    "class": "d-flex align-center justify-space-between ga-2 flex-wrap py-3",
                    "style": {"borderTop": f"1px solid {_LINE}", "fontVariantNumeric": "tabular-nums"},
                },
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
                        props={"size": "small", "color": _PINE if record.get("reward") is not None else None},
                    ),
                ],
            )
        )
    return _panel(
        _node(
            "div",
            props={"class": "px-4 px-sm-5"},
            content=[
                _node("h3", "最近领取记录", props={"class": "text-subtitle-1 font-weight-bold py-3"}),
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
    content.extend([_hero(state, status, plugin_id), _history(state.get("history") or [])])
    return [_node("div", props={"class": "d-flex flex-column ga-4"}, content=content)]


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
                _option(grid, _field("VSwitch", "use_proxy", "使用 MoviePilot 代理", hideDetails=True, color="primary")),
                _option(grid, _field("VSwitch", "notify", "领取成功后通知", hideDetails=True, color="primary")),
            ],
        )
    ]
