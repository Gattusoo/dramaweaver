# production/asset-vision-review Specification

## Purpose

把"盲生成"图片变成可校验生成：生成后自动做视觉质检，对照分镜要求打一致性分、给出可执行改进建议，并把结论写入资产元数据；低质量只标记与建议，不自动产生额外费用。

## Requirements

### Requirement: 生成后自动质检

图片生成成功后，系统 SHALL 在视觉能力启用时自动质检该资产，并把结论写入 `asset.metadata.quality`（含 `analysis`、可选 `comparison`、`suggestions`、`needs_regeneration`）。质检失败或跳过 SHALL NOT 改变资产状态，也 SHALL NOT 使生成任务失败。`assistant_budget.max_vision_cost` 非空时 SHALL 作为本次质检的累计视觉费用上限：质检开始时记录基准，每完成一次视觉调用后按费用增量对账，达到或超过上限 SHALL 停止后续视觉调用（不再做一致性对比或改进建议），并在结果中标记 `budget_stopped=true`；已完成的步骤结果 SHALL 保留。

#### Scenario: 质检写入元数据

- **WHEN** 图片生成完成且视觉能力启用
- **THEN** 资产 `metadata.quality` 包含分析结果
- **AND** 存在问题时 `needs_regeneration=true`

#### Scenario: 质检失败不影响生成

- **WHEN** 视觉调用抛错
- **THEN** 生成任务仍成功，资产为 READY
- **AND** 日志记录跳过原因

#### Scenario: 累计费用超限停止后续调用

- **WHEN** `max_vision_cost=0.05`，单次视觉调用计费 0.04
- **THEN** 分析调用后累计 0.04 仍继续一致性对比
- **AND** 对比后累计 0.08 超限，跳过改进建议且 `budget_stopped=true`
- **AND** 结果不标记 `skipped`

### Requirement: 低质量资产标记与建议

一致性低于阈值或分析发现问题时，系统 SHALL 生成可执行的改进建议（含可直接追加到生图 prompt 的 `prompt_patch`）。系统 SHALL NOT 自动重新生成图片——重生成须经提案或用户确认路径。

#### Scenario: 低分给建议

- **WHEN** 资产一致性为 0.6
- **THEN** 质检结果包含 `suggestions` 与 `prompt_patch`
- **AND** 不自动派发重生成任务

### Requirement: Agent 主动分析工具

系统 SHALL 提供 `analyze_generated_image` 工具，使助手可分析本剧已生成的图片资产；跨短剧资产 SHALL 拒绝访问。

#### Scenario: 跨剧访问被拒

- **WHEN** 传入不属于当前短剧的资产 id
- **THEN** 工具返回错误，不泄露该资产内容
