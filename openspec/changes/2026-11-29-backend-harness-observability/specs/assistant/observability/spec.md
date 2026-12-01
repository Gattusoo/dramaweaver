## ADDED Requirements

### Requirement: 运行指标

系统 SHALL 从事件日志派生并暴露运行指标，至少包括工具调用量/成功率、无效调用、工具延迟分位、run 状态与时长、token、费用、审批等待时长、恢复成功率、压缩次数与计划步骤状态。指标维度 SHALL 使用白名单，SHALL NOT 包含 prompt、模型输出或参数正文。共享部署 SHALL 支持每日 rollup 表以避免全表扫描。指标 SHALL 可按时间、工具、模型分组查询。

#### Scenario: 工具成功率可查

- **WHEN** 管理员按时间范围查询工具指标
- **THEN** 返回调用量、成功率与 p95 延迟

#### Scenario: 维度受限

- **WHEN** 请求未在白名单中的维度
- **THEN** 返回 400，不执行高基数聚合

#### Scenario: 无正文泄漏

- **WHEN** 检查指标响应
- **THEN** 不包含 prompt、输出或参数正文

### Requirement: 审计账本

系统 SHALL 提供只追加的 `AssistantAuditLog`，记录 `actor / action / target / run_id / tool_name / decision / args_hash / result / ip / user_agent / created_at`。审计 SHALL NOT 提供更新或删除 API，SHALL NOT 存储参数正文。工具调用、审批、计划审批、技能审核、扩展启停与配置变更 SHALL 写入审计。

#### Scenario: 审批可追溯

- **WHEN** 用户批准或拒绝一次执行审批
- **THEN** 审计记录审批人、决策、参数 hash 与时间

#### Scenario: 不可篡改

- **WHEN** 尝试通过 API 修改或删除审计记录
- **THEN** 请求被拒绝

#### Scenario: 不存正文

- **WHEN** 检查审计记录
- **THEN** 只含参数 hash 与决策，不含参数值

### Requirement: 回放与告警

系统 SHALL 提供只读回放接口，按 `after_seq` 返回事件、工具调用、审批、计划步骤与压缩时间线，SHALL NOT 重新执行工具或产生费用。系统 SHALL 对预算超限、审批超时、重复投递、恢复失败、工具错误率异常与 journal 延迟触发告警，并支持去重、静默窗口与分级。指标保留 90 天、审计 1 年、回放 30 天，均可配置。

#### Scenario: 回放只读

- **WHEN** 请求某 run 的回放
- **THEN** 返回时间线，不执行工具、不产生费用

#### Scenario: 告警去重

- **WHEN** 同一告警在静默窗口内重复触发
- **THEN** 只保留一条并累计次数

#### Scenario: 过期清理

- **WHEN** 数据超过保留期
- **THEN** 清理任务删除过期事件，快照与运行摘要仍可读
