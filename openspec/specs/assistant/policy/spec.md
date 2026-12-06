# assistant/policy Specification

## Purpose

工具策略引擎：按工具的 effect/cost/reversibility 元数据与用户信任策略（trust tier、审批模式）决定每次调用的处置——直接执行、需审批、或拒绝。未登记 manifest 的工具 fail-closed；策略与 manifest、审批、RunSpec 共用同一元数据来源，不各自维护白名单。

## Requirements

### Requirement: 确认阶段声明

每个工具 manifest SHALL 声明 `confirmation_stage`，取值 `none / proposal_apply / execution`。`requires_confirmation` SHALL 只在该阶段生效，不得同时触发执行审批和提案 apply 确认。未声明时 SHALL 按类别推导：`proposal` 与生成提案工具 → `proposal_apply`；其余 `requires_confirmation=true` → `execution`；否则 `none`。

#### Scenario: 提案工具执行层允许

- **WHEN** 策略引擎评估 `propose_shot_delete` 或 `request_generation`
- **THEN** 返回 `allow` 且 `stage=proposal_apply`；确认由提案 apply 承担，不创建执行审批

#### Scenario: 直接写工具需要执行审批

- **WHEN** 策略引擎评估 `memory_save` / `memory_record_save` / `inspiration_save`
- **THEN** 返回 `ask` 且 `stage=execution`

### Requirement: 工具策略决策

系统 SHALL 在工具执行前由 `PolicyEngine` 对 `(profile, tool, args, manifest, user, context)` 计算 `allow / ask / deny`，并返回 `effect / stage / reason / risk / requires_confirmation / matched_rule / policy_fingerprint`。决策顺序 SHALL 为：显式 deny → 未登记 deny → `proposal_apply` allow → 声明了 host/tool allowlist 的工具不匹配 deny → `execution` 且（cost/external/destructive 或 high/critical 或 requires_confirmation）ask → `none` allow → 其他 allow。没有 allowlist 的外部工具（如 `chain_tools`）落到 ask，不得因“external”直接 deny。`args` SHALL 参与决策：`web_fetch` 看 host，`chain_tools` 看每一步，`load_skill` 看是否加载 `tools.py`。

#### Scenario: 只读工具直接允许

- **WHEN** 策略引擎评估只读工具
- **THEN** 返回 `allow`，`stage=none`

#### Scenario: 生成工具执行层允许

- **WHEN** 策略引擎评估 `request_generation`
- **THEN** 返回 `allow`，`stage=proposal_apply`，不创建执行审批

#### Scenario: 外网工具按域名白名单

- **WHEN** 策略引擎评估 `web_fetch` 且 host 在 `WEB_FETCH_ALLOWED_HOSTS`
- **THEN** 返回 `allow`；host 不在白名单则返回 `deny`

#### Scenario: 技能代码激活不是只读

- **WHEN** `load_skill` 会加载 `tools.py`（`exec_module`）
- **THEN** 不得按 `skill` 类别 blanket allow；返回 `ask` 或 `deny`，取决于 skills 目录是否仅管理员可写

#### Scenario: 未知工具拒绝

- **WHEN** 策略引擎评估未登记工具或无 manifest 的注册表工具
- **THEN** 返回 `deny`，执行器不调用工具

#### Scenario: 直接执行类关键风险询问

- **WHEN** 工具 `confirmation_stage=execution` 且风险为 `critical`
- **THEN** 返回 `ask`，不得自动放行；能改成提案的动作应改为 `proposal_apply`

#### Scenario: 提案类关键风险执行层允许

- **WHEN** `propose_shot_delete` 的风险为 `critical` 但 `stage=proposal_apply`
- **THEN** 执行层返回 `allow`；apply 由提案/trust 管，`SHOT_DELETE` 不自动 apply
