# Spec Delta

## ADDED Requirements

### Requirement: 生成后自动质检

图片生成成功后，系统 SHALL 在视觉能力启用时自动质检该资产，并把结论写入 `asset.metadata.quality`（含 `analysis`、可选 `comparison`、`suggestions`、`needs_regeneration`）。质检失败或跳过 SHALL NOT 改变资产状态，也 SHALL NOT 使生成任务失败。

#### Scenario: 质检写入元数据

- **WHEN** 图片生成完成且视觉能力启用
- **THEN** 资产 `metadata.quality` 包含分析结果
- **AND** 存在问题时 `needs_regeneration=true`

#### Scenario: 质检失败不影响生成

- **WHEN** 视觉调用抛错
- **THEN** 生成任务仍成功，资产为 READY
- **AND** 日志记录跳过原因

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
