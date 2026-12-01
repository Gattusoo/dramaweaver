# Spec Delta

## ADDED Requirements

### Requirement: base_url SSRF 防护

系统 SHALL 在 `AIProvider.base_url` 入库前与 `/providers/{id}/test/` 发起请求前，校验目标地址非私有/回环/链路本地/云 metadata（`169.254.169.254`）网段，且 scheme 仅限 `http`/`https`。校验失败 SHALL 返回 400 而非发起请求。连接测试的错误回显 SHALL 为分类文案（如"连接超时"/"鉴权失败"/"不可达"），SHALL NOT 回显原始异常字符串或响应体，避免泄露内网拓扑。

#### Scenario: 拒绝云 metadata 地址

- **WHEN** 管理员设置 `base_url=http://169.254.169.254/latest/meta-data/`
- **THEN** 序列化校验返回 400，不写入数据库

#### Scenario: 测试端点不请求内网

- **WHEN** 管理员对一个 `base_url` 指向私有网段的 provider 调用 `/providers/{id}/test/`
- **THEN** 返回 400，服务器不发起任何出站请求

#### Scenario: 错误回显脱敏

- **WHEN** provider 测试因鉴权失败返回 401
- **THEN** 响应为"鉴权失败"分类文案，不含原始响应体或 `str(exc)`

### Requirement: API Key 传输脱敏

系统 SHALL 在 `AIProvider` 的 API 响应中 NOT 返回 `api_key_encrypted` 明文。该字段 SHALL 为 write-only（POST/PUT 接收，GET 不返回明文），GET 响应 SHALL 仅返回 `has_key` 布尔或脱敏占位。适配器读取侧 SHALL 不受影响。

#### Scenario: GET 不泄露明文 key

- **WHEN** 管理员 GET `/ai-gateway/providers/`
- **THEN** 响应 JSON 不含任何 provider 的明文 API key

#### Scenario: 写入与读取保持可用

- **WHEN** 管理员 POST `/providers/` 携带 api_key，随后适配器调用该 provider
- **THEN** key 被正确写入，适配器能读取并使用

### Requirement: import 计数与实际一致

`import_provider_models` SHALL 在 `bulk_create` 后按实际创建行数报告 `imported`，重复目标名 SHALL 在计数前去重，`ignore_conflicts` 静默丢弃的冲突 SHALL NOT 计入 `imported`。返回的 `imported`/`skipped`/`failed` SHALL 与数据库实际变化一致。

#### Scenario: 重复名不虚增计数

- **WHEN** 请求 `model_names=['gpt-4o','gpt-4o','claude-3']` 且均不存在
- **THEN** `imported` 计数为 2（去重后），与新增 DB 行数一致
