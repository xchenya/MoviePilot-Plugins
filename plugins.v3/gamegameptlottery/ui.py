"""Native MoviePilot V3 settings and draw history."""

from .site import SiteError, amount


def node(name, text=None, content=None, **props):
    value = {"component": name}
    if text is not None:
        value["text"] = str(text)
    if props:
        value["props"] = props
    if content is not None:
        value["content"] = content
    return value


def field(name, model, label, hint="", **props):
    if hint:
        props.update(hint=hint, **{"persistent-hint": True})
    return node(name, model=model, label=label, **props)


def row(*fields):
    return node("VRow", content=[
        node("VCol", content=[item], cols=12, md=width) for width, item in fields
    ])


def card(title, content):
    return node("VCard", content=[
        node("VCardTitle", title),
        node("VCardText", content=content),
    ], **{"class": "mb-3"})


def form():
    return [node("VForm", content=[
        card("抽奖设置", [
            row(
                (4, field("VSwitch", "enabled", "启用定时抽奖")),
                (4, field("VSwitch", "notify", "发送结果通知")),
                (4, field("VCronField", "cron", "定时执行（北京时间）")),
            ),
            row(
                (6, field("VTextField", "daily_target", "每日目标抽数",
                          "每日最多发起的抽数。设置 10 可连续单抽十次。",
                          type="number", min=1, max=100, step=1)),
                (6, field("VTextField", "interval", "单抽间隔（秒）",
                          type="number", min=5, max=300, step=1)),
            ),
            row(
                (6, field("VTextField", "reserve", "最低保留魔力", type="number", min=0, step="any")),
                (6, field("VTextField", "max_cost", "单抽魔力上限", type="number", min=0, step="any")),
            ),
        ]),
        card("站点连接", [
            row(
                (6, field("VSelect", "cookie_source", "Cookie 来源", items=[
                    {"title": "MoviePilot 站点管理", "value": "site"},
                    {"title": "自定义 Cookie", "value": "custom"},
                ])),
                (6, field("VSwitch", "use_proxy", "使用 MoviePilot 代理")),
            ),
            row(
                (6, field("VTextField", "cookie", "保存自定义 Cookie", "留空保留上次保存的值。",
                          type="password", autocomplete="off")),
                (6, field("VTextField", "user_agent", "覆盖 User-Agent", "留空使用 MoviePilot 的 User-Agent。")),
            ),
            field("VSwitch", "clear_cookie", "清除已保存的自定义 Cookie"),
        ]),
        card("保存后执行", [
            row(
                (4, field("VSwitch", "check_once", "检查连接", "读取余额、单抽费用和今日用量。")),
                (4, field("VSwitch", "run_once", "立即抽奖一次", "按今日剩余目标抽取，可能消耗魔力。")),
                (4, field("VSwitch", "acknowledge_pending", "核对后解除暂停", "先去站点确认待核对的一抽。")),
            ),
            node("div", "一次选一项。保存配置会停止旧任务继续抽取，已提交的一抽仍会记录结果。",
                 **{"class": "text-caption"}),
        ]),
    ])]


def _g(value):
    try:
        return f"{amount(value):,f}"
    except SiteError:
        return "—"


def _prize_table(prizes):
    prizes = sorted(prizes.items(), key=lambda item: (-item[1], item[0]))
    if not prizes:
        return node("div", "暂无已确认奖品。")
    return node("VTable", density="compact", content=[
        node("thead", content=[node("tr", content=[node("th", "奖品"), node("th", "次数")])]),
        node("tbody", content=[
            node("tr", content=[node("td", prize), node("td", count)]) for prize, count in prizes
        ]),
    ])


def _daily(day):
    prizes = day.get("prizes", {})
    confirmed = sum(prizes.values())
    unverified = confirmed - day.get("verified", 0)
    return [
        node("div", f"确认 {confirmed} 抽 · 占用每日目标 {day.get('attempted', 0)} 次"),
        node("div", f"已核对消耗 {_g(day.get('spent', '0'))} 魔力"
             + (f" · {unverified} 抽的实际消耗待核对" if unverified else "")),
        _prize_table(prizes),
    ]


def page(state, today, error=""):
    snapshot = state.get("snapshot") or {}
    last = state.get("last") or {}
    pending = state.get("pending")
    alert = error or (f"{last['time']} · {last['message']}" if last
                      else "请先在配置中勾选检查连接并保存。")
    content = [node("VAlert", text=alert, type="warning" if error or last and not last["ok"] else "info",
                    variant="tonal", **{"class": "mb-3"})]
    if pending:
        content.append(node("VAlert", text=f"{pending['time']} 有一抽结果待核对。请查站点记录后解除暂停。",
                            type="warning", variant="tonal", **{"class": "mb-3"}))
    if snapshot:
        quota = f"站点已抽 {snapshot['used']}"
        if snapshot["limit"] > 0:
            quota += f" / {snapshot['limit']}"
        ready = snapshot["ready"] and (snapshot["limit"] == 0 or snapshot["used"] < snapshot["limit"])
        site_details = [
            node("div", f"读取时间 {snapshot['time']}"),
            node("div", f"余额 {_g(snapshot['balance'])} 魔力 · 单抽 {_g(snapshot['price'])} 魔力"),
            node("div", quota + (" 次 · 当前可抽奖" if ready else " 次 · 当前不可抽奖")),
        ]
        latest = snapshot.get("latest")
        if latest:
            site_details.append(node("div", f"站点最近记录 {latest['time']} · {latest['prize']} · 消耗 {_g(latest['cost'])} 魔力"))
        content.append(card("站点状态", site_details))
    account_days = {
        key.split(":", 1)[1]: daily for key, daily in state.get("days", {}).items()
        if key.startswith(f"{snapshot.get('uid')}:")
    }
    content.append(card(f"今日奖品 · {today}", _daily(account_days.get(today, {}))))
    previous = [
        node("VExpansionPanel", content=[
            node("VExpansionPanelTitle", day),
            node("VExpansionPanelText", content=_daily(daily)),
        ]) for day, daily in sorted(account_days.items(), reverse=True) if day < today
    ]
    if previous:
        content.append(card("历史每日统计", [node("VExpansionPanels", content=previous, variant="accordion")]))
    return content
