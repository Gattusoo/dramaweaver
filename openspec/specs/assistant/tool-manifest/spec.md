# assistant/tool-manifest Specification

## Purpose

工具清单（manifest）与能力 profile：为每个内置工具登记稳定元数据（effect 读/写、cost none/paid、reversibility 可撤销性、requires_confirmation 语义拆分），作为策略引擎、RunSpec、审计、MCP 的单一元数据来源；能力 profile 按场景（聊天、剧本、分镜、生成、审核）收窄工具面，默认关闭、先影子观测（D-004）；工具增删有覆盖率约束（`missing_manifests()` 为空）。

## Requirements

### Requirement: 工具清单覆盖与元数据

系统 SHALL 为每个内置助手工具提供不可变 `ToolManifest`，至少包含 `name / category / risk / effect / requires_confirmation / idempotent / reversible / cost_hint / timeout_s / profile_tags / version`。未知工具 SHALL 返回空清单并由策略层 fail-closed，SHALL NOT 猜测默认值。系统 SHALL 提供 `missing_manifests()` 覆盖检查与顺序无关的 SHA-256 `manifest_hash`。

#### Scenario: 全部内置工具有清单

- **WHEN** 测试枚举全部内置工具并调用 `missing_manifests()`
- **THEN** 返回空集合

#### Scenario: 未知工具不猜测

- **WHEN** 查询未登记工具的清单
- **THEN** 返回 `None`，调用方必须按拒绝处理

#### Scenario: 清单 hash 稳定

- **WHEN** 以不同顺序传入同一组工具名
- **THEN** `manifest_hash` 相同且长度为 64

### Requirement: 能力 profile 过滤

系统 SHALL 提供 `chat / script / storyboard / generation / review / admin` 六个能力 profile，并通过 `tool_specs_for(profile)` 返回该 profile 的工具 schema 子集。未知 profile SHALL 返回空集而不是全集。profile 过滤默认关闭，开关关闭时工具面 SHALL 与改造前完全一致。未登记清单的动态工具在开启过滤后 SHALL 按未知工具排除（fail-closed）。

#### Scenario: 生成 profile 只含生成工具

- **WHEN** 请求 `generation` profile 的工具面
- **THEN** 包含 `request_generation`，不包含提案写工具

#### Scenario: 未知 profile 拒绝

- **WHEN** 请求未声明的 profile
- **THEN** 返回空集，模型收不到任何工具

#### Scenario: 默认开关关闭

- **WHEN** 未开启 profile 开关
- **THEN** 默认工具面与改造前一致，既有测试全绿
