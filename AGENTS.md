# MoviePilot-Plugins 项目指令

这是 `xchenya/MoviePilot-Plugins`，维护 xchenya 的 MoviePilot 第三方插件市场。市场读取 `main` 分支。

## 文档入口

- [README.md](README.md) 收录插件列表、安装方式和仓库目录。
- [V3 插件开发指南](docs/Plugin_Development.md) 说明 SDK、生命周期、界面和测试。[V2 开发指南](docs/V2_Plugin_Development.md) 和 [V3 迁移指南](docs/V3_Plugin_Adaptation.md) 用于维护旧插件。
- [仓库与发布指南](docs/Repository_Guide.md) 说明市场索引、版本规则和发布流程。

## 开发与设计

- 新插件优先使用 V3，目录为 `plugins.v3/<小写主类名>/`，市场索引为 `package.v3.json`。优先复用 `app.sdk` 的公开能力，配置和数据按插件实例保存。
- 配置页和详情页优先使用 MoviePilot 原生 Vuetify 组件。按操作分组，提供清晰的标签、校验和状态反馈，并适配窄屏与宿主主题。Vue 联邦组件使用局部样式。
- 涉及扣费或写入站点的自动化须明确启用，提交前核对条件，结果不明时暂停并保留记录供核验。凭据和私密数据留在宿主配置或插件实例数据中，日志和测试使用脱敏信息。

## 测试与发布

- 新增 V3 插件时在 `tests/v3/<小写主类名>/` 添加测试，以模拟响应覆盖关键流程。优先在 MoviePilot V3 的 Python 环境运行相关测试或 `python tests/run.py`。
- 发布时同步插件类版本、市场索引版本和最新更新记录，并核对市场索引及所需的发布文件。
