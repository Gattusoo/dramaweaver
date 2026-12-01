# ai-gateway/vision Specification

## Purpose

让网关支持图片输入：把图片与文本一起发给声明 `supports_vision` 的模型并返回文本结果，处理 http(s)、data URI 与本地媒体路径三种图片来源；无可用视觉模型时明确报错，由业务侧降级而非静默失败。

## Requirements

### Requirement: 视觉模型路由

系统 SHALL 支持视觉调用：把图片与文本一起发送给支持图片输入的模型，并返回文本结果。候选链 SHALL 只包含 `capabilities.supports_vision` 为真的启用模型，顺序为助手模型 → 助手/LLM 降级链 → 全局 LLM 备用。无可用视觉模型时 SHALL 抛出明确错误，调用方据此降级为不使用视觉分析。

#### Scenario: 无视觉模型时报错

- **WHEN** 配置中没有任何模型声明 `supports_vision`
- **THEN** 视觉调用抛出错误并提示需要设置 `supports_vision`
- **AND** 业务调用方降级为不做视觉分析，不使主任务失败

#### Scenario: 图片编码

- **WHEN** 传入本地 `/media/...` 图片路径
- **THEN** 系统读取文件并转为 base64 data 传入模型
- **AND** 传入 `http(s)` 地址时原样使用 URL

### Requirement: 图片分析与一致性检查

系统 SHALL 提供图片分析（场景、人物、构图、氛围、可见文字、问题）与剧本一致性检查（0-1 分数、符合点、不符合点、结论）。分数低于 0.8 SHALL 判定为不一致。

#### Scenario: 结构化分析

- **WHEN** 对一张已生成的镜头图调用分析
- **THEN** 返回 `scene/characters/composition/mood/text/issues` 字段
- **AND** 模型返回非 JSON 时抛出降级错误而不是返回空结构

#### Scenario: 一致性判定

- **WHEN** 视觉模型返回 consistency=0.6
- **THEN** 结果为 `consistent=false`
- **AND** 该资产被标记为需要重新生成

### Requirement: 视觉预算降级

视觉分析 SHALL 受 `assistant_budget.max_vision_cost` 限制；预算为 0 或不可用时 SHALL 跳过分析并返回 `skipped=true`，不得使生成任务失败。

#### Scenario: 预算为 0 跳过

- **WHEN** `max_vision_cost=0`
- **THEN** 质检返回 `skipped=true`
- **AND** 资产保持 READY 且 `needs_regeneration=false`
