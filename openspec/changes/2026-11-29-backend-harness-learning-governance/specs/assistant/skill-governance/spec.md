## ADDED Requirements

### Requirement: 技能候选

系统 SHALL 提供 `SkillCandidate`，记录 `name / description / content / source / evidence / status / confidence / content_hash / created_by / reviewed_by / reviewed_at / reject_reason`。学习链路 SHALL 默认只写 `DRAFT` 或 `PENDING_REVIEW` 候选，SHALL NOT 直接激活。候选 SHALL 按 `(name, content_hash)` 去重，重复学习只追加证据。候选 SHALL 拒绝密钥、可执行代码、shell 命令与越权工具声明，正文上限 8 KB。学习失败 SHALL NOT 影响主轮次。

#### Scenario: 新技能默认不生效

- **WHEN** 学习产生新候选
- **THEN** 状态为 `DRAFT/PENDING_REVIEW`，运行期不可见

#### Scenario: 重复学习去重

- **WHEN** 相同名称与内容再次被学习
- **THEN** 不创建新候选，只追加证据

#### Scenario: 越权候选被拒

- **WHEN** 候选声明的工具超出当前 profile 或包含可执行代码
- **THEN** 校验失败，候选不可批准

### Requirement: 技能版本与冻结

系统 SHALL 提供 `SkillVersion`，同一技能 SHALL 只有一个 `ACTIVE` 版本。批准候选 SHALL 生成新版本并激活；运行期 `load_skill` SHALL 只加载 `ACTIVE` 版本。`RunSpec` SHALL 记录 `name + version + content_hash`，恢复 SHALL 按 RunSpec 版本加载，SHALL NOT 使用最新版；版本缺失 SHALL 转 `RECOVERY_REQUIRED`。系统 SHALL 支持回滚到指定版本并保留旧版本。

#### Scenario: 批准生成版本

- **WHEN** 审核人批准候选
- **THEN** 创建新 `SkillVersion` 并置为 `ACTIVE`

#### Scenario: 单技能单活跃版本

- **WHEN** 批准新版本
- **THEN** 旧活跃版本转为 `SUPERSEDED`

#### Scenario: 恢复按冻结版本

- **WHEN** 恢复一个已开始 run 且技能已有新版本
- **THEN** 使用 RunSpec 记录的旧版本

#### Scenario: 回滚

- **WHEN** 管理员回滚技能到指定版本
- **THEN** 新 run 使用回滚版本，旧版本保留
