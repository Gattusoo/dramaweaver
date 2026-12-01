# Spec Delta

## MODIFIED Requirements

### Requirement: 用户凭证表

系统 SHALL 提供 `UserProviderCredential`（user / provider / label / encrypted_key / is_active / last_verified_at，(user, provider) 唯一）存储用户自带 Key。Key SHALL 以部署主密钥对称加密落库，SHALL NOT 以明文出现在任何响应、日志或审计中。接口 SHALL 只写：POST/PUT 接收明文，GET 只返回末 4 位与 label。任何用户（含平台管理员、属主）SHALL NOT 读取他人凭证。

凭证 SHALL 只能绑定 `visibility=custom` 且 `created_by` 为当前用户的供应商：platform 行的 Key 由平台维护；为他人 custom 行创建/修改凭证 SHALL 返回 400（字段 `provider`），平台管理员不豁免。同一 `(user, provider)` 重复创建 SHALL 返回 400 字段级错误「该供应商已存在凭证。」，SHALL NOT 落库或返回 5xx。

凭证属主私有：list SHALL 只返回当前用户的行；detail / PATCH / DELETE / verify 他人凭证 SHALL 返回 404（避免存在性泄露）。列表分页 SHALL 有稳定排序（`-created_at, -id`）。

#### Scenario: 凭证写入与脱敏回显

- **WHEN** 用户 POST 凭证（provider + 明文 Key）
- **THEN** 落库为密文；GET 响应只含末 4 位与 label，无明文

#### Scenario: 凭证属主私有

- **WHEN** 用户 B（含平台管理员）请求读取/修改/删除/校验用户 A 的凭证
- **THEN** 返回 404；凭证不属剧资源，属主也不可读成员凭证
- **AND** GET 列表只含请求者本人的凭证

#### Scenario: 只能绑定本人自定义供应商

- **WHEN** 用户尝试为他人创建的 `visibility=custom` 供应商创建凭证
- **THEN** 返回 400，`data.errors.provider` 指明只能为自己的自定义供应商配置凭证
- **AND** 该凭证不落库；`annotate_chain_with_source` 仍将他人 custom 节点视为无凭证并剔除

#### Scenario: 重复凭证返回 400

- **WHEN** 同一用户对同一 custom 供应商第二次 POST 凭证
- **THEN** 返回 400，`data.errors.provider=["该供应商已存在凭证。"]`
- **AND** 凭证行数不变，响应不为 500

#### Scenario: 凭证校验端点

- **WHEN** 用户对某凭证调用 verify
- **THEN** 系统以最小请求探测供应商，成功回写 last_verified_at；失败返回分类文案（如"鉴权失败"），不回显原始响应

#### Scenario: 分页稳定

- **WHEN** 用户有多条凭证并分页读取
- **THEN** 两次相同请求的 id 顺序一致（按 `-created_at, -id`）
