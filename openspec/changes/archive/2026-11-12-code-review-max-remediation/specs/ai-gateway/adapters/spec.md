# Spec Delta

## MODIFIED Requirements

### Requirement: LLM 适配器接口

系统 SHALL 提供 LLMAdapter 统一接口，包含 generate(prompt, system_prompt, parameters) -> {text, usage, model} 和 stream_generate(...) -> Iterator[{text, usage}]。usage 包含 input_tokens 和 output_tokens。各 LLM provider（OpenAI / DeepSeek / Qwen / Claude）SHALL 实现此接口，将各自的 API 格式转换为统一输入输出。`generate`（单轮补全）与 `chat`（多轮工具调用）方法 SHALL 以一致的防御性方式解析 provider 响应：用 `(data.get('choices') or [{}])[0]` 取首 choice，`message.content` 缺失时降级为空串而非抛 `KeyError`/`IndexError`/`TypeError`。当 provider 返回 HTTP 200 但 body 含 `error` 字段时，SHALL 识别并抛为业务错误。`generate` 的解析健壮性 SHALL NOT 低于 `chat`。

#### Scenario: 调用 LLM 生成剧本大纲

- **WHEN** Gateway 调用 LLMAdapter.generate(prompt="生成10集霸总短剧大纲", system_prompt="你是编剧...", parameters={"temperature": 0.7})
- **THEN** 适配器调用底层 provider API，返回 {text: "第一集...", usage: {input_tokens: 500, output_tokens: 2000}, model: "deepseek-v3"}

#### Scenario: DeepSeek 兼容 OpenAI 格式

- **WHEN** DeepSeekLLMAdapter 接收请求
- **THEN** 由于 DeepSeek API 兼容 OpenAI 格式，适配器直接转发请求，仅替换 base_url 和 model_name

#### Scenario: content 为 null 不抛异常

- **WHEN** provider 返回 200 且 `choices[0].message.content` 为 `null`（如仅含 tool_calls）
- **THEN** `generate` 返回空串内容，不抛 TypeError

#### Scenario: error envelope 识别

- **WHEN** provider 返回 200 且 body 为 `{"error": {...}}`
- **THEN** 抛出业务错误而非 IndexError
