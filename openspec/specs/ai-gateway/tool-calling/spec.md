# ai-gateway/tool-calling Specification

## Purpose
定义 LLM 多轮对话与工具调用的统一接口：适配器以 content-block 格式收发 text / tool_use / tool_result，Gateway.chat 复用熔断、限流、降级与计费，并只在支持工具调用的模型之间降级。

## Requirements

### Requirement: 多轮工具调用接口

LLM 适配器 SHALL 提供 chat(messages, system, tools, parameters) 方法，统一使用 content-block 格式（text、tool_use、tool_result）。Claude 适配器 SHALL 原样透传；OpenAI 兼容适配器 SHALL 在内部与 tool_calls / role=tool 双向转换。Gateway.chat SHALL 复用熔断、限流、降级与计费逻辑。

#### Scenario: OpenAI 兼容模型调用工具

- **WHEN** DeepSeek 返回 tool_calls
- **THEN** 结果被转换为 tool_use block，下一轮的 tool_result 被转换回 role=tool 消息

### Requirement: 仅在支持工具的模型间降级

Gateway.chat 的降级链 SHALL 优先使用 assistant_failover，未配置时使用 llm_failover，并 SHALL 过滤掉 capabilities.supports_tools 不为真的模型。过滤后为空时 SHALL 抛出明确错误，SHALL NOT 退化为纯文本调用。

#### Scenario: 降级链中混有不支持工具的模型

- **WHEN** 首选模型熔断，降级链中的下一个模型不支持工具调用
- **THEN** 跳过该模型，使用再下一个支持工具调用的模型
