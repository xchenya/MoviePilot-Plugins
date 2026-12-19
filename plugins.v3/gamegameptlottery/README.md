# GameGamePT 自动抽奖

MoviePilot V3 插件。支持定时抽奖、保存后手动运行、余额保留、单抽费用限制、奖品汇总通知和每日历史。[GameGamePT 幸运大转盘](https://www.gamegamept.com/luckywheel.php)

已核对站点页面并完成离线回归。真实账号的扣费与中奖回执待联调。

## 设置

1. 在 MoviePilot 站点管理中填写或更新 GameGamePT 的 Cookie。也可以在插件里选择自定义 Cookie，填写后保存。
2. 勾选「检查连接」并保存。详情页会显示站点最近一次读取的余额、单抽费用、今日用量和个人最新抽奖记录。
3. 设置每日目标和最低保留魔力。需要立刻执行时勾选「立即抽奖一次」并保存。定时运行默认关闭，可按北京时间设置 Cron。

每日目标按北京时间为本插件发起的请求计数。站点上限有正数时也会约束抽奖。网页的十连抽会连续发起十次单抽，插件可用每日目标 `10` 执行同样的序列。每次提交前会核对余额和单抽费用。默认目标为每天一抽，间隔五秒，保留 10,000 魔力，单抽上限 1,000 魔力。

每次收到成功回执就记录奖品。实际消耗取自个人记录中能与该抽奖对应的条目，包含零消耗。断线、超时或回执异常会暂停后续抽奖，并保留原请求供核对。在站点检查个人记录后，用同一个账号勾选「核对后解除暂停」并保存。原请求仍占用当日目标。

定时、手动运行和奖品统计参考了 [JinxJie 的包子幸运大转盘](https://github.com/JinxJie/MoviePilot-Plugins/tree/main/plugins.v3/baozilottery)。

## 1.0.1 - Proxy failure boundary

When MP proxy mode is enabled without a usable host proxy configuration, the plugin stops explicitly instead of silently changing to a direct connection.
