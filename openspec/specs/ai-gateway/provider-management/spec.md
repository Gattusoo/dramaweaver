# ai-gateway/provider-management Specification

## Purpose
定义 AI 供应商、模型和智能体配方的管理 API：供应商与模型的增删改查（含连接信息、能力描述与成本配置），以及智能体配方的增删改查与克隆为私有副本，供 AI Gateway 路由与生产流水线选用。

## Requirements

### Requirement: AIProvider CRUD

系统 SHALL 提供 AIProvider 的 CRUD API（/api/ai-providers/），按 `visibility` 分流权限：

- **platform 行**：仅平台管理员可创建/修改/删除；可携带平台 Key，可经 `SAFE_FETCH_ALLOWED_HOSTS` 指向内网。普通用户可读取平台目录，写操作 SHALL 被拒绝——对象级修改/删除返回 403，创建返回 400（`errors.visibility`）。
- **custom 行**：已认证用户可创建，`created_by` 自动为请求者，SHALL NOT 携带平台 Key，SHALL 仅接受公网 HTTPS；创建者本人可读可写，平台管理员可读取与维护全部行；其他普通用户不可见，PATCH/DELETE SHALL 返回 404。
- 创建时需提供 name、provider_type、base_url、priority、rate_limit、timeout_seconds、retry_count；platform 行还需 api_key（加密存储）。

对象级权限 SHALL 先于请求体校验执行：普通用户 PATCH/DELETE platform 行 MUST 返回 403，而不是把权限错误包装成 400 字段错误。

读序列化 SHALL 回显 `visibility`（platform / custom）与只读 `service_fee_per_call`（int 分/次）：平台供应商（visibility=platform）的 `service_fee_per_call` SHALL 为 `null`（按用量计价，无固定服务费）；自定义供应商（visibility=custom）SHALL 取部署配置 `SERVICE_FEE_PER_CALL`（默认 0）。该字段只读，SHALL NOT 接受客户端写入；读取不得泄露 `api_key` 明文或加密值。

#### Scenario: 创建供应商

- **WHEN** admin POST /api/ai-providers/ 创建 DeepSeek provider
- **THEN** AIProvider 创建成功，api_key 加密存储

#### Scenario: 读取服务费率

- **WHEN** 已认证用户 GET /api/ai-providers/，`SERVICE_FEE_PER_CALL=5`
- **THEN** custom 行 `service_fee_per_call=5`，platform 行 `service_fee_per_call=null`
- **AND** 响应同时含 `visibility`，供前端展示「平台按量计价 / 我的渠道」
- **AND** 响应不含任何 Key 明文或密文

#### Scenario: 费率不可写

- **WHEN** 客户端提交 `service_fee_per_call` 到 AIProvider 写接口
- **THEN** 该字段被忽略（只读），费率仍由部署配置决定

#### Scenario: 普通用户创建自定义供应商

- **WHEN** 普通用户 POST 合法公网 HTTPS 的 visibility=custom 供应商
- **THEN** 201，created_by 为请求者，visibility=custom，has_key=false
- **AND** 列表可见 platform 行 + 自己的 custom 行，不含他人 custom 行

#### Scenario: 普通用户写 platform 行被拒

- **WHEN** 普通用户 PATCH/DELETE 一个 platform 行
- **THEN** 返回 403（对象级权限），不修改数据
- **AND** 普通用户 POST platform 行返回 400，`errors.visibility` 说明 platform 行仅平台管理员可创建/修改

#### Scenario: 他人 custom 行不可见

- **WHEN** 普通用户 B GET/PATCH/DELETE 用户 A 的 custom 行
- **THEN** 返回 404（queryset 按 platform + 本人 custom 过滤）
- **AND** 平台管理员仍可读取/维护全部行

#### Scenario: 自定义供应商仅公网 HTTPS

- **WHEN** 普通用户创建 visibility=custom 的供应商，base_url 为 `http://` 或解析到内网地址
- **THEN** 返回 400 指明仅接受公网 HTTPS

#### Scenario: 读取不回显 Key

- **WHEN** 任意用户 GET /api/ai-providers/
- **THEN** 响应不含 `api_key_encrypted` 明文/密文，只有 `has_key` 与 `visibility` / `created_by`

### Requirement: AIModel CRUD

系统 SHALL 提供 AIModel 的 CRUD API（/api/ai-models/），仅 admin 角色可操作。创建时关联 AIProvider，提供 model_name、display_name、model_type、capabilities、cost_config。

#### Scenario: 创建模型

- **WHEN** admin 为 DeepSeek provider 创建 AIModel model_name="deepseek-v3"
- **THEN** AIModel 创建成功，关联到 DeepSeek provider

### Requirement: AgentConfig CRUD 与克隆

系统 SHALL 提供 AgentConfig 的 CRUD API（/api/agent-configs/），producer 及以上角色可操作。提供 POST /api/agent-configs/{id}/clone/ 端点克隆配方，创建 is_template=false 的新配方，复制全部配置字段。

#### Scenario: 克隆系统模板

- **WHEN** producer POST /api/agent-configs/{id}/clone/ 克隆一个 is_template=true 的模板
- **THEN** 新 AgentConfig 创建成功，is_template=false，created_by 为当前用户，全部配置字段复制

### Requirement: base_url SSRF 防护

系统 SHALL 在 `AIProvider.base_url` 入库前与任何出站请求前，校验目标地址非私有/回环/链路本地/云 metadata（`169.254.169.254`）网段，且 scheme 仅限 `http`/`https`。校验失败 SHALL 返回 400 而非发起请求。连接测试的错误回显 SHALL 为分类文案（如"连接超时"/"鉴权失败"/"不可达"），SHALL NOT 回显原始异常字符串或响应体，避免泄露内网拓扑。

平台供应商（visibility=platform，仅平台管理员可配置）SHALL 可通过 `SAFE_FETCH_ALLOWED_HOSTS` 白名单指向内网服务（Ollama/ComfyUI 等）。自定义供应商（visibility=custom，用户可建）SHALL 仅接受公网 HTTPS：scheme 非 HTTPS 或解析到非公网地址即拒绝（400）。出站请求 SHALL 经统一安全出口：连接前校验 URL、连接后校验实际对端 IP（DNS rebinding 防护）、SHALL NOT 自动跟随重定向（`follow_redirects=False`），3xx 的 Location SHALL 逐跳重新校验且跳数受限。

#### Scenario: 拒绝云 metadata 地址

- **WHEN** 管理员设置 `base_url=http://169.254.169.254/latest/meta-data/`
- **THEN** 序列化校验返回 400，不写入数据库

#### Scenario: 测试端点不请求内网

- **WHEN** 管理员对一个 `base_url` 指向私有网段的 provider 调用 `/providers/{id}/test/`
- **THEN** 返回 400，服务器不发起任何出站请求

#### Scenario: 错误回显脱敏

- **WHEN** provider 测试因鉴权失败返回 401
- **THEN** 响应为"鉴权失败"分类文案，不含原始响应体或 `str(exc)`

#### Scenario: 自定义供应商仅公网 HTTPS

- **WHEN** 普通用户创建 visibility=custom 的供应商，base_url 为 `http://` 或解析到内网地址
- **THEN** 返回 400 指明仅接受公网 HTTPS

#### Scenario: 重定向不绕过校验

- **WHEN** 供应商地址返回 302 且 Location 指向内网地址
- **THEN** 出站出口对该 Location 重新校验并拒绝跟随；请求不落到内网目标

#### Scenario: 白名单内网供应商可用

- **WHEN** 平台管理员配置内网 Ollama 供应商且其 host 在 `SAFE_FETCH_ALLOWED_HOSTS`
- **THEN** 该平台供应商的出站调用放行；普通用户无法创建指向该 host 的 custom 供应商

### Requirement: API Key 传输脱敏

系统 SHALL 在 `AIProvider` 的 API 响应中 NOT 返回 `api_key_encrypted` 明文。该字段 SHALL 为 write-only（POST/PUT 接收，GET 不返回明文），GET 响应 SHALL 仅返回 `has_key` 布尔或脱敏占位。适配器读取侧 SHALL 不受影响。`api_key_encrypted` 语义 SHALL 为平台 Key（仅平台供应商携带，可空）；用户自带 Key SHALL 存储于用户凭证表（见 `ai-gateway/credentials`），SHALL NOT 出现在供应商目录。

#### Scenario: GET 不泄露明文 key

- **WHEN** 管理员 GET `/ai-gateway/providers/`
- **THEN** 响应 JSON 不含任何 provider 的明文 API key

#### Scenario: 写入与读取保持可用

- **WHEN** 管理员 POST `/providers/` 携带 api_key，随后适配器调用该 provider
- **THEN** key 被正确写入，适配器能读取并使用

#### Scenario: 自定义供应商不带平台 Key

- **WHEN** 用户创建 visibility=custom 的供应商
- **THEN** 目录行不携带平台 Key；调用时走属主凭证（见 `ai-gateway/credentials`），目录仅承担地址/适配器/计价信息

### Requirement: import 计数与实际一致

`import_provider_models` SHALL 在 `bulk_create` 后按实际创建行数报告 `imported`，重复目标名 SHALL 在计数前去重，`ignore_conflicts` 静默丢弃的冲突 SHALL NOT 计入 `imported`。返回的 `imported`/`skipped`/`failed` SHALL 与数据库实际变化一致。

#### Scenario: 重复名不虚增计数

- **WHEN** 请求 `model_names=['gpt-4o','gpt-4o','claude-3']` 且均不存在
- **THEN** `imported` 计数为 2（去重后），与新增 DB 行数一致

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
