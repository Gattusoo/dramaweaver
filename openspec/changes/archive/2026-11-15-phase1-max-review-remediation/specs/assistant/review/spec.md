# Spec Delta

## ADDED Requirements

### Requirement: 主观审查输出规整的健壮性

系统 SHALL 提供基于模型的分集主观审查，返回按维度组织的评分、问题与亮点，并可合并确定性审查结果生成审查报告。对模型输出做规整时，系统 SHALL 容忍任意畸形形态：维度字段缺失、为 `null`、为数组、为字符串或其它非对象类型时，系统 SHALL 按该维度缺失处理并使用默认值，SHALL NOT 抛出异常。规整步骤 SHALL 位于审查调用的降级边界之内，任何解析或规整异常 SHALL 降级为可辨识的审查结果，审查接口 SHALL NOT 返回 5xx。

当模型输出完全不可用时，系统 SHALL 返回可辨识的降级结果（例如标记为审查不可用或返回空维度评分），使调用方能够区分"审查失败"与"剧本评分确实很低"。

#### Scenario: 维度为 null

- **WHEN** 模型返回 `{"dimensions": null}`
- **THEN** 审查接口正常返回，各维度按缺失处理，不返回 5xx

#### Scenario: 维度为数组

- **WHEN** 模型返回 `{"dimensions": ["structure"]}`
- **THEN** 审查接口正常返回，各维度按缺失处理，不返回 5xx

#### Scenario: 维度为字符串

- **WHEN** 模型返回 `{"dimensions": "good"}`
- **THEN** 审查接口正常返回，不返回 5xx

#### Scenario: 模型输出完全不可用

- **WHEN** 模型返回内容无法解析为任何结构化审查结果
- **THEN** 返回可辨识的降级结果，与"评分为 0 的正常审查结果"可区分
