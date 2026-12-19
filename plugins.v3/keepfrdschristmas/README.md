# FRDS 圣诞礼盒签到

MoviePilot v3 独立插件。支持 PT@KEEPFRDS [圣诞倒数日历](https://pt.keepfrds.com/christmas.php#christmas-calendar)的每日签到。

## 安装

在 MoviePilot v3 的第三方插件市场加入 `https://github.com/xchenya/MoviePilot-Plugins`。刷新市场后，搜索并安装 **FRDS 圣诞礼盒签到**。

## 配置与使用

- 点击状态页右下角的 **设置**，可调整站点连接、签到计划和领取通知。
- **站点 Cookie** 默认从 MoviePilot 的 FRDS 站点管理读取。也可切换到**自定义 Cookie**，粘贴 FRDS 请求头里的 Cookie。后续保存时留空会保留已有自定义 Cookie。
- **自动领取** 默认关闭。开启后按北京时间执行，默认每天 `08:12`，领取窗口为 12 月 1 日至 24 日。按需开启 MoviePilot 代理和领取成功通知。
- **保存后运行一次** 保存后核验并尝试领取北京时间当天的礼盒。开关自动复位，关闭自动领取时也可使用。
- **刷新状态** 只读取站点。识别到北京时间当天的领取按钮后，可点击日期格或 **领取今日礼盒** 签到。
- **累计获得魔力** 汇总当前账号当年 12 月 1–24 日已核验金额的礼盒。同一天只计一次，站点同步的历史奖励也计入，未知金额标为待核验。
- **十二月礼盒** 按北京时间显示每秒更新的圣诞倒计时，并在 24 格日历中突出当天。点击已打开的日期可查看奖励、计算依据、点赞数和提示词。详情内支持点赞与取消点赞，结果以站点核验为准。点击 **复制提示词** 可复制正文。
- **最近领取记录** 显示日期与奖励。插件实际领取过的记录显示北京时间。网页已领取的历史记录也可同步，站点未提供领取时间时显示时间未知。
- 领取后会回读日历确认结果。遇到响应中断且无法核验时，当天暂停自动重复提交，可刷新状态或到活动页查看。

## 验证范围

已在站点活动页核对日期按钮和点赞表单。离线测试覆盖只读刷新、当天领取、历史礼盒回看、点赞与取消点赞及结果核验。

## 1.3.3 - Proxy failure boundary

When MP proxy mode is enabled without a usable host proxy configuration, the plugin stops explicitly instead of silently changing to a direct connection.
