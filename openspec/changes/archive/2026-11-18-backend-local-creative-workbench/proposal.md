# Proposal: 本地优先的 AI 创作工作台

## Why

项目最初按企业级多租户平台选型，但当前目标是个人/小团队使用、导出 MP4/SRT 的创作工具。现有剧本、资产版本、依赖失效、预览渲染与视频合成功能已经具备主体；主要缺口是本地启动依赖偏重、创作参数未进入生成逻辑、项目缺少可移植清单、修改后的重做粒度偏粗，以及成片缺少明确的鉴权下载契约。

本次方向是**保留 Django 创作内核，把企业外围改成可选能力，优先补齐可恢复、可局部重做、可预览、可导出的创作闭环**，不重写为 ComfyUI 插件、FastAPI 服务或新的 Agent 框架。

## What Changes

- 增加显式 `DEPLOYMENT_MODE=local|shared`：本地默认 SQLite + 本地文件 + 数据库持久化任务队列 + 单个 worker；shared 保留现有 Celery/Redis、用户成员、权限和凭证能力。两种模式复用现有生成函数与 `TaskRecord`。
- 本地模式只允许回环监听和本机初始化管理员身份，不自动关闭 shared 模式认证，也不对局域网/公网隐式放行。
- 为短剧增加版本化 `project.json` 项目清单、稳定资源标识、内容寻址原始资产和可删除缓存；支持项目导出与导入预览/恢复。数据库是在线索引与运行状态，清单是备份/交换格式，不建立双向实时同步。
- 为生成资产补可复现的生成规格和规范化输入指纹；未改变的输入可复用现有 READY 资产，显式重做仍创建新版本。按内容/资产类型分别失效，避免改一句对白就重做无关图片。
- 建立统一的创作参数解析层，接通已支持的 `gen_params.style/aspect_ratio` 与配方 `style_params`；不支持的 `create_type/duration/count` 明示为保留字段，不静默声称已生效。
- 保留现有整集低清 PREVIEW 与正式 VIDEO 分层；补母版 MP4 鉴权下载，沿用已有 SRT/VTT 导出，不引入 Remotion 或 OpenTimelineIO。
- **BREAKING（仅显式 local 模式）**：不要求 Redis/Celery，使用本机单 worker；shared 默认行为保持兼容。
- 本变更是创作域规划，不实施 Agent Harness 的三个既有修复变更；与生产派发共用的改动按 design 的兼容策略协调。

## Capabilities

### New Capabilities

- `platform/local-runtime`: 本地/共享双模式配置、持久化任务执行器、启动健康检查与故障恢复。
- `creation/workspace`: 版本化项目清单、稳定标识、原始资产/缓存目录、项目导出与导入恢复。
- `creation/incremental-generation`: 规范化生成规格、输入指纹、依赖影响预检、选择性失效和局部重建。
- `production/export`: 当前成片 MP4 鉴权下载及与现有字幕导出的统一创作交付行为。

### Modified Capabilities

- `pipeline/task-dispatcher`: 任务传输从 Celery 唯一实现扩展为 local/shared 可替换执行器，状态、去重、重试和恢复语义保持一致。
- `data-model/asset-lifecycle`: Asset 增加生成规格与输入指纹要求，复用不得覆盖显式重做/版本历史。
- `pipeline/dependency-redo`: 重做按受影响类型和依赖图精确失效，支持生成前影响范围预检。
- `production/asset-generation`: Play 创作参数按明确优先级进入图片/视频生成，缺省保持既有行为。
- `platform/configuration`: 增加本地/共享运行配置、回环绑定与本地数据目录约定。

## Impact

- **代码**：creation 的模型/迁移、dispatcher、tasks、redo、views/serializers；新增 workspace、runtime、generation/export 服务；settings、URL、部署文档与测试。
- **API**：本地运行状态、项目导出/导入、重做影响预检、成片下载；既有生成和预览 API 尽量保持。
- **依赖**：本地默认不新增基础设施；优先复用 Django/SQLite/FFmpeg，不引入 LangGraph、Remotion、OTIO 或独立 DAG 引擎。
- **不删除**：billing/distribution/public_api、成员/凭证等已有模块本变更不静默删除；本地模式不调用计费闸，shared 模式原有接线遗留另行处理。
- **前端边界**：本仓库仅登记 API 消费清单，不修改 `shortplayweb`；前端本地模式展示、导入恢复、影响预检与下载入口另立前端变更。
