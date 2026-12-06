# Proposal: Harness 工具清单与能力 profile

> 父计划：Agent Harness 跨领域改造（P0-1）。本变更只做工具契约层，不改工具执行语义。

## Why

当前 `apps/creation/assistant/tools.py` 有 40 个注册工具，默认暴露 32 个，但工具只有 `name / description / input_schema` 三个维度：

- 无法回答“这个工具会不会写库、会不会花钱、能不能撤销”。
- 无法按场景收窄工具面（聊天、剧本、分镜、生成、审核拿到的是同一套）。
- 无法为策略引擎、RunSpec、审计、MCP 提供稳定元数据。
- 工具新增/删除没有覆盖率约束，容易漏登记。

## What Changes

### 1. 新增 `ToolManifest`

`apps/creation/assistant/tool_manifest.py` 新增不可变数据结构：

| 字段 | 类型 | 说明 |
|------|------|------|
| `name` | str | 工具名，全局唯一 |
| `category` | str | `read / proposal / generate / review / memory / skill / inspiration / interaction / meta` |
| `risk` | str | `low / medium / high / critical` |
| `effect` | str | `read / write / external / cost` |
| `requires_confirmation` | bool | 是否默认需要确认 |
| `idempotent` | bool | 同参数重复执行是否安全 |
| `reversible` | bool | 是否有撤销/回滚路径 |
| `cost_hint` | str | `none / token / billing` |
| `timeout_s` | int | 建议超时 |
| `profile_tags` | tuple[str, ...] | 适用能力 profile |
| `version` | int | 清单版本，默认 1 |

### 2. 登记全部内置工具

为 40 个 `@tool` 全部登记清单；提供：

- `manifest_for(name) -> ToolManifest | None`
- `missing_manifests() -> set[str]`
- `manifest_hash(names) -> str`（顺序无关 SHA-256）
- `manifest_payload(name) -> dict`

**未知工具不猜测**：`manifest_for` 返回 `None`，由策略层 fail-closed。

### 3. 能力 profile

新增固定 profile：

| profile | 用途 | 工具面 |
|---------|------|--------|
| `chat` | 纯对话/查询 | 只读 + 交互 |
| `script` | 剧本创作 | 只读 + 提案 |
| `storyboard` | 分镜 | 只读 + 提案 + 图像分析 |
| `generation` | 生成执行 | 只读 + 生成 |
| `review` | 审核 | 只读 + 审核 |
| `admin` | 管理 | 全部 |

`tool_specs_for(profile, specs=None)` 返回过滤后的工具 schema；profile 未声明时返回空集（fail-closed），不返回全集。

### 4. 影子接线（默认关闭）

`application/settings.py` 增加：

```python
ENABLE_HARNESS_TOOL_PROFILES = _env("ENABLE_HARNESS_TOOL_PROFILES", "false")...
HARNESS_TOOL_PROFILE = (_env("HARNESS_TOOL_PROFILE", "admin") or "admin").strip().lower()
```

默认 `false`，保持现有 32 工具面不变；打开后 runner 按 `HARNESS_TOOL_PROFILE`（默认 `admin`）过滤，未知 profile fail-closed 为空工具面。P0 只验证接线，不改默认行为；按会话/任务选择 profile 留给 P1-3。

## Non-goals

- 不修改任何工具的执行逻辑或返回结构。
- 不启用 profile 过滤（默认关闭）。
- 不引入 MCP、审批、RunSpec（后续 change）。
- 不删除/重命名现有工具。

## Capabilities

- ADDED `assistant/tool-manifest`：工具元数据、覆盖率、profile、hash。

## Impact

- 新增 `apps/creation/assistant/tool_manifest.py`。
- 新增 `apps/creation/tests/test_harness_contracts.py` 中 manifest 用例。
- 修改 `application/settings.py` 两个配置项（开关 + profile 选择）。
- 不迁移数据库。

## Acceptance

- [x] 40 个内置工具全部有清单，`missing_manifests() == set()`。
- [x] `manifest_hash` 对顺序不敏感、长度 64、稳定。
- [x] 每个 profile 的工具集是默认工具集的子集。
- [x] 未知 profile/未知工具 fail-closed。
- [x] 默认开关关闭时，现有 assistant 测试全绿，工具面与改造前完全一致。

## Risks

| 风险 | 缓解 |
|------|------|
| 清单与代码漂移 | 覆盖率测试 + 工具注册时断言 |
| profile 过度收窄导致能力缺失 | 默认关闭；先影子观测再启用 |
| 元数据判断主观 | 先按现有文档/实现登记，评审时逐项确认 |

## Dependencies

- 无。P1-2 第一阶段的 RunSpec 依赖本变更的 `manifest_hash`。
