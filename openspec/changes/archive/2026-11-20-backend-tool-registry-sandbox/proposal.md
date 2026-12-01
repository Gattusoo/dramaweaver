# Proposal: 工具注册表与沙箱执行（Phase 3.1 轨道 2 首项）

## Why

现有 27 个助手工具全部硬编码在 `tools.py`，新增工具必须改代码并重启服务；skills 机制虽支持用户目录动态加载 `tools.py`，但那是进程内裸 import（代码注释已自认风险同插件机制），无隔离、无超时、无资源边界。按 2026-11-18 Phase 3 双轨重排决议，工作台闭环后先做 ToolRegistry + 沙箱执行 + 链式调用——本地单人场景同样受益（用户可自建纯函数小工具），且是后续社区工具生态的安全试验床。

## What Changes

- 新增 `ToolRegistry` 模型：数据库存储工具定义（全局唯一 tool_name、类型 OFFICIAL/CUSTOM、分类、描述、JSON 入参 schema、handler 源码、作者、启用/验证标记、版本），创建/更新时静态编译与契约检查，与内置工具重名拒绝。
- 动态加载：runner 每轮读取的 `tool_specs()` 合并当前用户可见的已启用注册表工具，`run_tool` 在内置注册表未命中时回退查注册表；新增/停用下一轮生效、无需重启；坏条目跳过不拖垮轮次（对齐 skills 容错）。
- 沙箱执行：handler 以纯函数契约（`run(args: dict) -> dict`，JSON 进 JSON 出）在隔离子进程中执行——`python -I` 自包含 bootstrap、import 白名单钩子、builtins 裁剪、墙钟超时、输出上限、环境变量不继承；v1 无网络（外部集成 3.1.9 属企业扩展期）。
- 自定义工具 API：登录用户创建/管理自己的工具（创建默认停用，试运行端点以样例入参验证）；平台管理员可标记 verified（OFFICIAL 基础）。
- 链式调用 `chain_tools` 工具：步数 ≤5、仅注册表工具、禁止递归、上一步输出以 `prev` 键传入下一步，任一步失败返回已完成的部分结果。
- 开关 `ENABLE_TOOL_REGISTRY` 默认关闭；关闭时注册表零暴露（工具面/执行回退/API），行为与现状完全一致。不新增第三方依赖。

## 覆盖与延后（Phase 3.1 子项映射）

本变更实施：3.1.1（rating 字段除外）、3.1.2、3.1.5、3.1.6、3.1.8。
延后至企业扩展期（双轨决议，需真实用户生态）：3.1.3/3.1.4 市场与安装、3.1.7 完整审核流（本变更的 verified 标记为其基础）、3.1.9 外部集成（沙箱 v1 无网络）、3.1.10 评分评论、3.1.11 预填充、3.1.12 文档自动生成（本变更手写 API 文档）。主计划 `agent-maturity-upgrade/tasks.md` 的 Phase 3 任务不因此勾选或删除。

## Capabilities

### New Capabilities

- `assistant/tool-registry`: 工具注册表实体、动态加载与容错、沙箱执行边界、自定义工具管理与可见性、链式调用。

### Modified Capabilities

（无——`assistant/session` 的工具隔离与韧性要求不受影响：注册表工具经同一 `run_tool`/resilience 入口执行并计入预算，且不接触会话与短剧数据。）

## Impact

- **代码**：`apps/creation/assistant/{models.py, registry.py(新), tools.py, views.py, serializers.py}`、`apps/creation/assistant/sandbox/bootstrap.py`（新，自包含 stdlib-only）、迁移 `0017_toolregistry`、settings 开关与阈值、`application/urls.py`。
- **API**：`/api/assistant/tools/`（列表/创建/改/删/启停/试运行）。
- **依赖**：不新增（沙箱用 stdlib subprocess；不引入 RestrictedPython）。
- **安全**：handler 源码存库；仅作者自己的工具与 verified 官方工具对模型可见（描述注入面收敛为作者自伤）；沙箱无网络无文件访问；Windows 下无 RLIMIT，仅墙钟超时与输出上限（诚实记录，不假装有内存上限）。
- **前端边界**：工具管理 UI 归 `shortplayweb/openspec` 前端变更，本仓库仅登记 API 契约。
