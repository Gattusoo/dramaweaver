# Proposal: Harness 扩展中心（MCP / SkillPackage / Hooks）

> ❄️ **冻结待重审（2026-12-07）**：MVP 期间不实施本变更任何任务；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后按「成片贡献导向」裁决 keep/重写/废弃。见 D-032。注意：本变更与 P2-2 存在显式环形依赖，重评时需一并拆解。

> 父计划：Agent Harness 跨领域改造（P2-1）。依赖 P0-1 工具清单、P1-1 策略审批、P1-2 事件日志。

## Why

当前扩展能力只有 `apps/creation/assistant/registry.py` 的沙箱（AST/import 白名单、`python -I` 子进程、超时/输出上限），以及技能目录：

- 没有统一扩展协议，内置工具、注册表工具、技能各自为政。
- 没有 MCP 客户端，无法接入外部工具生态。
- 技能没有版本/冻结/权限边界，`load_skill` 只读文本。
- 没有生命周期钩子，观测与策略只能写死在 runner。
- 扩展失败会直接影响主循环，缺少隔离与降级。

## What Changes

### 1. 扩展协议

`apps/creation/assistant/extensions.py`：

```python
class Extension(Protocol):
    name: str
    version: str
    manifest: ExtensionManifest
    def tools(self) -> list[ToolSpec]: ...
    def hooks(self) -> dict[str, Hook]: ...
    async def health(self) -> bool: ...
    async def shutdown(self) -> None: ...
```

`ExtensionManifest`：

| 字段 | 说明 |
|------|------|
| `name / version` | 唯一标识 |
| `kind` | `builtin / registry / mcp / skill_package` |
| `permissions` | `tools / fs / network / secrets` |
| `tool_allowlist` | 允许暴露的工具 |
| `budget` | 每轮工具调用/超时/token 上限 |
| `trust` | `trusted / untrusted` |
| `manifest_hash` | 配置 hash |

### 2. 扩展注册表

`ExtensionRegistry`：

- 启动时加载内置扩展与配置中的外部扩展。
- 工具名统一命名空间：内置 `name`，MCP `mcp:<server>:<tool>`，技能包 `skill:<package>:<tool>`。
- 所有扩展工具必须能映射到 P0-1 `ToolManifest`；映射失败 fail-closed，不暴露。
- 扩展工具调用前仍走 P1-1 `PolicyEngine`；扩展不能绕过策略。
- 支持启用/禁用/回滚到上一版本（按 `version + manifest_hash`）。

### 3. MCP 适配器

`apps/creation/assistant/mcp.py`：

- 传输：`stdio`（子进程，`python -I` 或显式命令白名单）与 `http`（仅 allowlist 域名）。
- 配置：`command / args / cwd / env_allowlist / timeout_s / max_tools / tool_allowlist`。
- 环境变量默认清空，只透传 allowlist；不继承 `HOME`/`PATH` 之外的敏感变量。
- 工具 schema 校验；输出大小上限；二进制/非 JSON 输出拒绝。
- 工具名 `mcp:<server>:<tool>`；每个工具登记 `ToolManifest(category=meta, risk=... )`。
- 失败隔离：服务器不可用 → 工具不可见 + 健康事件；不拖垮主循环。
- 审计：每次调用记录 server/version/manifest hash/耗时/结果。

### 4. SkillPackage

`apps/creation/assistant/skill_package.py`：

- 目录结构：`SKILL.md` + `manifest.json`（name/version/allowed-tools/description）。
- 加载时计算 `content_hash`，冻结 `frozen_at`。
- `load_skill` 只返回冻结快照；运行中技能文件变化不生效。
- 技能的 `allowed-tools` 与当前 profile 取交集，**不能扩大**工具面/预算。
- 技能不能包含可执行代码；只做提示词与流程说明。
- 版本化与回滚由 P2-2 治理。

### 5. Hooks

统一钩子：

| 钩子 | 时机 | 能做什么 |
|------|------|----------|
| `PreToolUse` | 工具执行前 | 观测/审计；**不能授权** |
| `PostToolUse` | 工具执行后 | 观测/审计/指标 |
| `PreCompact` | 压缩前 | 保护重要消息 |
| `PostRun` | 轮次结束 | 汇总/学习候选 |

- 默认只观测；返回值不能改变 allow/ask/deny，授权只由 `PolicyEngine` 决定。
- 钩子超时 200ms，异常隔离，失败只记日志。
- 钩子执行记录进 P1-2 journal。

### 6. 配置与沙箱

- `HARNESS_EXTENSIONS`（JSON 或配置文件路径）声明启用项、allowlist、预算。
- 外部代码只在子进程/MCP 中运行，不进程内 import 不可信代码。
- 每个扩展独立预算；超限自动禁用并告警。
- 扩展 manifest 变更需要重启或显式 reload。

## Non-goals

- 不做第三方插件市场/签名分发。
- 不做多租户强隔离（沿用当前部署边界）。
- 不允许扩展直接读写数据库；只能通过工具接口。
- 不做 P3 画布扩展（后续）。

## Capabilities

- ADDED `assistant/extension-hub`：扩展协议、注册表、MCP、SkillPackage、Hooks。
- MODIFIED `assistant/tool-registry`：工具来源扩展化，统一命名空间与清单映射。
- MODIFIED `assistant/skills`：技能包版本/冻结/权限交集。
- MODIFIED `assistant/trace`：扩展调用 span 增加 `extension/version/manifest_hash`。

## Impact

- 新增 `extensions.py`、`mcp.py`、`skill_package.py`。
- `apps/creation/assistant/registry.py`：接入扩展注册表。
- `apps/creation/assistant/runner.py`：钩子与扩展工具调用。
- `application/settings.py`：`HARNESS_EXTENSIONS` 等配置。
- 测试：扩展协议、MCP 假服务器、技能权限交集、钩子隔离。
- 文档：扩展开发指南、配置示例、安全边界。
- 不迁移数据库（配置先行；如需持久化再评估）。

## Acceptance

- [ ] 扩展工具必须映射 `ToolManifest`，否则不可见。
- [ ] MCP 工具不能绕过 `PolicyEngine`；未授权调用被拒。
- [ ] 技能不能扩大工具面/预算；运行中改文件不生效。
- [ ] 钩子异常/超时不影响主循环。
- [ ] 扩展可禁用、可回滚到上一版本。
- [ ] MCP 服务器不可用时主循环正常，工具降级不可见。
- [ ] 每次扩展调用可审计（server/version/hash/耗时）。

## Risks

| 风险 | 缓解 |
|------|------|
| 供应链/恶意 MCP | 命令白名单、env 清空、输出上限、allowlist |
| 扩展拖慢主循环 | 独立超时/预算、健康检查、失败隔离 |
| 技能提权 | `allowed-tools` 与 profile 取交集 |
| 钩子改变授权 | 钩子只观测；授权唯一入口是 PolicyEngine |
| 配置漂移 | manifest hash + reload 显式化 |

## Dependencies

- P0-1 工具清单（扩展工具必须登记）。
- P1-1 策略审批（扩展调用统一走策略）。
- P1-2 事件日志（钩子/扩展审计）。
- P2-2 技能治理（版本/回滚）。
