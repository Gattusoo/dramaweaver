# Spec Delta

## MODIFIED Requirements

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