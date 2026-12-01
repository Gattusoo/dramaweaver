# ai-gateway/routing-failover Specification Delta

## MODIFIED Requirements

### Requirement: 三层路由决策

系统 SHALL 对每次 AI 调用执行三层路由决策：(1) 从 AgentConfig 读取主模型 FK -> 确定 AIModel -> 确定 AIProvider；(2) 检查该 provider 的熔断器状态，OPEN 则跳过；(3) 检查该 provider 的限流状态，超 RPM 或并发数则等待或降级。三层均通过后才调用适配器。

助手聊天调用 SHALL 额外支持按任务复杂度的多级模型选择：配置了多档模型时，低复杂度任务用小档位、高复杂度任务用大档位；对应档位未配置 SHALL 回退默认助手模型（行为与单档配置一致）。摘要类辅助调用 SHALL 优先使用小档位模型。

#### Scenario: 正常路由

- **WHEN** 收到 IMAGE_GEN 调用请求，AgentConfig.image_model 指向 SD-XL
- **THEN** 路由层读 AIModel -> AIProvider(SD本地, priority=1)，熔断器 CLOSED，限流未超限，调用 SDImageAdapter

#### Scenario: 熔断跳过

- **WHEN** 主 provider 熔断器状态为 OPEN
- **THEN** 路由层跳过该 provider，进入降级链查找下一个可用 provider

#### Scenario: 简单任务用小模型

- **WHEN** 助手轮次复杂度低于下阈值且配置了小档位模型
- **THEN** 该轮次使用小档位模型发起调用

#### Scenario: 未配置档位回退

- **WHEN** 对应复杂度档位未配置模型
- **THEN** 回退默认助手模型，调用行为与单档配置一致
