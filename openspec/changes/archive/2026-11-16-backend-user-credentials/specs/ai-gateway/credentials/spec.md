# Spec Delta

## ADDED Requirements

### Requirement: 用户凭证表

系统 SHALL 提供 `UserProviderCredential`（user / provider / label / encrypted_key / is_active / last_verified_at，(user, provider) 唯一）存储用户自带 Key。Key SHALL 以部署主密钥对称加密落库，SHALL NOT 以明文出现在任何响应、日志或审计中。接口 SHALL 只写：POST/PUT 接收明文，GET 只返回末 4 位与 label。任何用户（含平台管理员、属主）SHALL NOT 读取他人凭证明文。

#### Scenario: 凭证写入与脱敏回显

- **WHEN** 用户 POST 凭证（provider + 明文 Key）
- **THEN** 落库为密文；GET 响应只含末 4 位与 label，无明文

#### Scenario: 凭证属主私有

- **WHEN** 用户 B（含平台管理员）请求读取用户 A 的凭证列表
- **THEN** 返回 403；凭证不属剧资源，属主也不可读成员凭证

#### Scenario: 凭证校验端点

- **WHEN** 用户对某凭证调用 verify
- **THEN** 系统以最小请求探测供应商，成功回写 last_verified_at；失败返回分类文案（如"鉴权失败"），不回显原始响应

### Requirement: 属主凭证解析

生成任务的渠道解析 SHALL 按属主身份进行：降级链节点为平台供应商（visibility=platform）时使用平台 Key；为自定义供应商（visibility=custom）时使用属主（剧的 created_by）对该供应商的 active 凭证。属主无可用凭证时该节点 SHALL 视为不可用并按降级链既有语义跳过，SHALL NOT 使用触发用户的凭证（触发用户可能是任何剧内成员）。

#### Scenario: 成员触发用属主凭证

- **WHEN** editor 成员触发某 custom 节点的生成，属主有该供应商凭证而成员没有
- **THEN** 调用使用属主凭证

#### Scenario: 属主无凭证节点跳过

- **WHEN** 降级链含 custom 节点而属主凭证被删除或停用
- **THEN** 该节点不可用，链路跳到下一节点，跳过原因入任务记录

#### Scenario: 降级链标注来源

- **WHEN** 降级链解析结果被序列化
- **THEN** 每个节点带 source 标注（platform / credential），供前端展示"平台模型 / 我的渠道"
