# Spec Delta

## ADDED Requirements

### Requirement: 资源限额与派发闸

系统 SHALL 按属主施加资源限额：并发渲染任务（默认 2）、并发 AI 生成任务（默认 10，超出排队）、每日渲染时长（超限返回 HTTP 402 与业务码 4029）。数值 SHALL 进配置，平台管理员 SHALL 可按用户覆盖（UserQuotaOverride）。任务派发 SHALL 按固定顺序：先取并发槽位（拿不到则排队，不产生预扣），再预扣积分（失败则释放槽位并返回 402/4001）——预扣失败 SHALL NOT 占住并发槽位，预扣成功但任务取消 SHALL 归还槽位与预扣。`ENABLE_BILLING_HOLD` SHALL 提供应急旁路（关闭时跳过预扣直接派发，限额闸保留）。

#### Scenario: 槽位满不预扣

- **WHEN** 属主并发 AI 任务已达上限，新任务到达
- **THEN** 新任务排队，不产生 hold 流水

#### Scenario: 预扣失败释放槽位

- **WHEN** 任务取得并发槽位后预扣失败（余额不足）
- **THEN** 槽位立即归还，响应 402/4001，无余额变动

#### Scenario: 每日渲染时长超限

- **WHEN** 属主当日渲染累计时长达到上限，再次派发渲染任务
- **THEN** 返回 402 / 业务码 4029；次日自动恢复

#### Scenario: 按用户覆盖限额

- **WHEN** 管理员对某用户设置并发渲染 4
- **THEN** 该用户按 4 生效；删除覆盖行后回退全局默认

### Requirement: 降级链双轨计价与回退开关

降级链节点 SHALL 带来源（平台模型 / 我的渠道）与单价（积分）。用户渠道节点的每次成功调用 SHALL 按次收取服务费（`SERVICE_FEE_PER_CALL`，默认 0）落 fee 流水。跨路线回退（平台模型 → 我的渠道）SHALL 默认关闭（`ENABLE_CROSS_ROUTE_FALLBACK=false` 时该方向节点跳过并记 cross_route_blocked）；我的渠道 → 平台模型方向默认允许。每次实际降级 SHALL 写任务记录并推送事件（使用的模型、来源、计价）。属主账号的单任务结算额达到告警阈值 SHALL 触发属主告警事件（含触发成员标识）。

#### Scenario: 服务费按次落账

- **WHEN** 属主凭证路由的调用成功且 `SERVICE_FEE_PER_CALL=5`
- **THEN** 流水产生 fee(-5)；配置为 0 时不产生 fee 行

#### Scenario: 跨路线回退默认拒绝

- **WHEN** 配方降级链从平台模型回退到我的渠道节点，`ENABLE_CROSS_ROUTE_FALLBACK` 未开启
- **THEN** 该节点被跳过并记录 cross_route_blocked；开启开关后可回退且计价正确

#### Scenario: 降级事件

- **WHEN** 运行中发生降级
- **THEN** 任务记录含降级明细（模型、来源、单价），事件流推送 route_fallback

#### Scenario: 属主大额告警

- **WHEN** 成员触发的单任务结算额达到 `OWNER_ALERT_THRESHOLD_POINTS`
- **THEN** 推送属主告警事件，事件含 triggered_by 标识
