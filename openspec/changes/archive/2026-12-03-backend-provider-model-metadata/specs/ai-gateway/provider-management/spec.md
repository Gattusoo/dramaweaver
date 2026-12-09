## ADDED Requirements

### Requirement: 供应商模型发现元数据

`GET /api/ai-gateway/providers/{id}/models/` 返回的 `models[]` SHALL 继续携带可选的 `capabilities` 与 `cost_config`，并按以下规则透传上游显式元数据；系统 SHALL NOT 按模型名、家族名或供应商名推断这些字段：

- `capabilities.context_window`：正整数；仅当上游显式返回 `context_length` / `context_window` 且值大于 0 时写入。
- `capabilities.supports_vision`：布尔；仅当上游显式声明输入模态包含 `image` 时写入 `true`。
- `capabilities.is_free`：布尔；仅当上游显式返回免费标记为 `true`，或 `pricing.prompt === 0` 且 `pricing.completion === 0` 时写入 `true`；部分价格为 0 不写入。
- 字段缺失、类型异常或解析失败时 SHALL 忽略该字段，不影响模型列表返回，SHALL NOT 写入猜测值。

静态 `KNOWN_MODELS` SHALL 仅为官方文档明确给出上下文、免费或视觉能力的模型补充上述键；未核实模型保持空 `capabilities`。`import_provider_models` SHALL 将发现结果中的 `capabilities` / `cost_config` 原样写入 `AIModel`，导入后可通过管理 API 读回。`AIModelSerializer` 的字段契约不变，本要求只扩展自由 JSON `capabilities` 的可选内容。

#### Scenario: 透传上下文与视觉能力

- **WHEN** 假 OpenAI 兼容端点返回 `context_length=128000` 且 `architecture.input_modalities=["text","image"]`
- **THEN** 发现结果该模型 `capabilities.context_window=128000`、`capabilities.supports_vision=true`

#### Scenario: 免费标记要求完整零价

- **WHEN** 上游返回 `pricing.prompt=0`、`pricing.completion>0`
- **THEN** 不写入 `capabilities.is_free`；仅两者都为 0 时才写入 `true`

#### Scenario: 缺字段不推断

- **WHEN** 上游模型响应不含上下文、价格或架构字段
- **THEN** 发现结果对应键不存在；不按模型名补值

#### Scenario: 字段类型异常被忽略

- **WHEN** 上游 `context_length` 为字符串或负数
- **THEN** 忽略该字段，模型列表仍正常返回

#### Scenario: 静态清单按官方文档补充

- **WHEN** `KNOWN_MODELS` 中某官方模型已核实 `context_window` / `supports_vision`
- **THEN** 发现结果携带这些键；未核实的模型保持空 `capabilities`

#### Scenario: 导入保留元数据

- **WHEN** 客户端导入一个发现结果中带 `capabilities.context_window` 的模型
- **THEN** 新建的 `AIModel.capabilities` 保留该键，管理 API 可读回
