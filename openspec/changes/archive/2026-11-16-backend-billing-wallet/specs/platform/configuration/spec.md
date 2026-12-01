# Spec Delta

## ADDED Requirements

### Requirement: 计费与限额配置

系统 SHALL 提供计费与限额配置项族：`REGISTER_GRANT_POINTS`（注册一次性赠金，整数分，默认 1000，0 即关闭）、`SERVICE_FEE_PER_CALL`（自带渠道按次服务费，整数分，默认 0）、`OWNER_ALERT_THRESHOLD_POINTS`（属主大额告警阈值，整数分）、并发限额默认值（渲染 / AI 生成）与每日渲染时长默认值、`ENABLE_BILLING_HOLD`（预扣闸应急旁路，默认开启）、`ENABLE_CROSS_ROUTE_FALLBACK`（平台→我的渠道方向回退，默认关闭）。全部配置项 SHALL 在配置模板（env.example）中列出并附说明，数值调整 SHALL NOT 需要改代码。

#### Scenario: 模板齐全可启动

- **WHEN** 全新检出仓库并以模板配置启动
- **THEN** 计费与限额配置全部有默认值，系统启动无缺失配置错误

#### Scenario: 关闭注册赠金

- **WHEN** `REGISTER_GRANT_POINTS=0`
- **THEN** 新用户注册不产生赠金流水，其余计费行为不变

#### Scenario: 调整服务费无需改码

- **WHEN** 运维把 `SERVICE_FEE_PER_CALL` 从 0 调为 5
- **THEN** 后续自带渠道调用按 5 分落账，无需代码变更或重启以外的部署动作

#### Scenario: 预扣闸应急旁路

- **WHEN** `ENABLE_BILLING_HOLD=false` 时任务派发
- **THEN** 跳过预扣直接派发（限额闸仍生效），产生的 settle 流水 balance_after 链保持可重放
