"""使用 MoviePilot v3 原生组件渲染礼盒和配置页面。"""

from .site import GIFT_COUNT, PAGE_URL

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
_DOOR_TEXT = {
    "claimed": "已打开",
    "available": "可领取",
    "expired": "已过期",
    "locked": "待解锁",
    "unknown": "待核验",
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
    """把活动倒数与当天操作放在日历上方。"""
    claimed = status == "claimed"
    available = status == "available"
    accent = _PINE if claimed else _CRANBERRY
    heading = [
        _node(
            "h2",
            "圣诞倒数日历",
            props={
                "class": "font-weight-bold",
                "style": {"fontSize": "clamp(1.35rem, 4vw, 1.8rem)", "lineHeight": 1.2},
            },
        ),
        _node("div", _STATUS_TEXT[status], props={"class": "text-body-2 font-weight-medium mt-2"}),
        _node("div", f"{state['today']} · 北京时间", props={"class": "text-caption text-medium-emphasis mt-1"}),
    ]
    hours = (state.get("countdown") or 0) // 3600
    days, hours = divmod(hours, 24)
    countdown = []
    if state.get("countdown"):
        countdown = [_node("div", props={"class": "ml-sm-auto"}, content=[
            _node("div", "距离圣诞节", props={"class": "text-caption text-medium-emphasis"}),
            _node("div", f"{days} 天 {hours} 小时", props={
                "class": "font-weight-bold text-h6",
                "style": {"fontVariantNumeric": "tabular-nums"},
            }),
        ])]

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
                    "background": "linear-gradient(116deg, #32795f29, #a43f540d 72%, transparent)",
                    "borderBottom": f"1px solid {_LINE}",
                },
            },
            content=[
                _node(
                    "div",
                    props={"class": "d-flex align-center flex-wrap ga-3"},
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
                        *countdown,
                    ],
                ),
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
    accent = _PINE if status == "claimed" else _CRANBERRY
    highlighted = today or status == "claimed"
    tile = _node("VBtn" if clickable else "div", props={
        "data-gift-day": day,
        "aria-current": "date" if today else None,
        "aria-label": f"12 月 {day} 日，{_DOOR_TEXT[status]}",
        "class": "rounded-lg px-1 py-2 d-flex align-center justify-center text-center",
        "style": {
            "width": "100%", "minWidth": 0, "height": "100%", "minHeight": "92px",
            "border": f"1px solid {accent if today else _LINE}",
            "background": f"{accent}18" if highlighted else "rgba(var(--v-theme-on-surface), .035)",
        },
        **({"variant": "flat", "ripple": True} if clickable else {}),
    }, content=[_node("div", content=[
        _node("div", f"{day:02d}", props={"class": "text-h6 font-weight-bold"}),
        _node("div", _DOOR_TEXT[status], props={"class": "text-caption text-medium-emphasis"}),
        *([_node("div", _reward(gift["reward"]), props={"class": "text-caption font-weight-medium"})]
          if status == "claimed" and gift.get("reward") is not None else []),
        *([_node("div", f"{gift['likes']:,} 人点赞", props={"class": "text-caption text-medium-emphasis"})]
          if status == "claimed" and isinstance(gift.get("likes"), int) else []),
    ])])
    if clickable:
        tile["events"] = {"click": {"api": path, "method": "POST", "params": {}}}
    return tile


def _gift_note(note):
    """在日期格上方显示礼盒奖励和可选中的提示词。"""
    details = [_node("div", _reward(note.get("reward")), props={"class": "text-subtitle-1 font-weight-bold"})]
    if isinstance(note.get("likes"), int):
        details.append(_node("div", f"{note['likes']:,} 人点赞", props={"class": "text-caption text-medium-emphasis"}))
    if note.get("formula"):
        details.append(_node("div", note["formula"], props={"class": "text-body-2 mt-2"}))
    if note.get("prompt"):
        details.extend([
            _node("div", "提示词", props={"class": "text-caption text-medium-emphasis mt-3"}),
            _node("div", note["prompt"], props={
                "class": "text-body-2 mt-1",
                "style": {"whiteSpace": "pre-wrap", "overflowWrap": "anywhere", "userSelect": "text"},
            }),
        ])
    return _node("details", props={"open": True, "class": "mb-4 pa-3 rounded-lg",
                                  "style": {"border": f"1px solid {_LINE}", "background": "#32795f12"}},
                 content=[_node("summary", f"12 月 {note['day']} 日礼盒", props={"class": "font-weight-bold"}),
                          _node("div", props={"class": "mt-2"}, content=details)])


def _calendar(state, plugin_id):
    """用自适应网格呈现 24 天，未核验的日期显示待核验。"""
    gifts = {entry["day"]: entry for entry in (state.get("calendar") or [])}
    opened = state.get("opened")
    total = state.get("total") or GIFT_COUNT
    progress = f"{opened} / {total}" if isinstance(opened, int) else f"— / {total}"
    progress_bar = []
    if isinstance(opened, int):
        progress_bar = [_node("VProgressLinear", props={
            "modelValue": opened, "max": total, "color": _PINE, "height": 4, "rounded": True,
            "class": "mt-2 mb-4", "aria-label": "礼盒开启进度",
        })]
    return _panel(_node("section", props={"class": "pa-4 pa-sm-5", "aria-label": "十二月礼盒"}, content=[
        _node("div", props={"class": "d-flex align-center justify-space-between flex-wrap ga-2 mb-2"}, content=[
            _node("h3", "十二月礼盒", props={"class": "text-subtitle-1 font-weight-bold"}),
            _node("div", props={"class": "d-flex align-center ga-1 text-caption text-medium-emphasis"}, content=[
                _node("span", "已打开"), _node("span", progress),
            ]),
        ]),
        *progress_bar,
        *([_gift_note(state["note"])] if state.get("note") else []),
        _node("div", props={"style": {
            "display": "grid", "gridTemplateColumns": "repeat(auto-fit, minmax(min(100%, 92px), 1fr))",
            "gap": "8px",
        }}, content=[_gift_tile(day, gifts.get(day, {}), state, plugin_id) for day in range(1, GIFT_COUNT + 1)]),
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
    content.extend([_hero(state, status, plugin_id), _calendar(state, plugin_id), _history(state.get("history") or [])])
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
                _option(grid, _field(
                    "VSwitch", "run_once", "保存后运行一次", color="primary",
                    hint="保存后核验并领取当天礼盒，开关自动复位。", persistentHint=True,
                )),
                _option(grid, _field("VSwitch", "use_proxy", "使用 MoviePilot 代理", hideDetails=True, color="primary")),
                _option(grid, _field("VSwitch", "notify", "领取成功后通知", hideDetails=True, color="primary")),
            ],
        )
    ]
