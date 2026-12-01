# Design: 计费错误契约与启动预检

## 决策 D1：同步 402 与异步 FAILED 是两条契约，不再互相冒充

派发闸有两个调用场景：

| 场景 | 请求是否有同步响应 | 余额不足表现 | 每日额度表现 | 槽位满表现 |
| --- | --- | --- | --- | --- |
| 同步门禁：assistant 发送、Play start 预检 | 有 | 402 + `code=4001` + `reason/needed/balance` | 402 + `code=4029` + `reason="daily_render_exhausted"` | 409 + `code=4090` + `reason="quota_exceeded"` |
| 异步派发：pipeline `dispatch_task`（生成/重做/预览/发布） | 无（202 + task_record_id） | TaskRecord FAILED，`error_message` 以「钱包余额不足：」开头 | TaskRecord FAILED，以「每日渲染时长超限：」开头 | TaskRecord FAILED，以「并发槽位已满：」开头 |

spec 原文在「资源限额与派发闸」写同步 402、在「派发闸接线」写 TaskRecord FAILED，二者本是不同层；本次把边界写进 spec，禁止异步路径吞掉预算错误后仍返回成功语义（见 D2）。`error_message` 的中文前缀作为**临时稳定标记**保留（前端已消费），后续如引入 `TaskRecord.error_code` 再替换，不在本变更做迁移。

## 决策 D2：Play start 用「预检」而不是事后补偿

现状顺序：`transition(OUTLINING)` → post_save → `dispatch_outline` → `_billing_gate` 可能 FAILED，但视图已成功返回。改为：

```
start:
  preflight_billing(play, task_type=OUTLINE)   # 只读：每日时长/估算/余额/槽位
    ├─ 拒绝 → 402 4001 / 402 4029 / 409 4090，Play 保持 DRAFT，不建 TaskRecord
    └─ 通过 → transition(OUTLINING) → post_save 派发（dispatch_gate 再校验一次）
```

取舍：

- **不在 transition 后回滚状态**：`pipeline/state-machine` 规定状态单向前进；为一次失败请求发明 `OUTLINING→DRAFT` 反向转换会破坏所有汇总/重做逻辑。
- **不在信号里抛异常回滚事务**：`_billing_gate` 的 FAILED TaskRecord 是可见审计（前端控制台/任务表依赖它）；让异常冒泡会连同记录一起回滚，丢失「为什么没启动」的证据。
- **预检与派发闸之间的竞态**：预检通过后、派发前余额/槽位可能被并发消耗。此时仍会留下 FAILED TaskRecord + Play=OUTLINING，这是本决策接受的残余风险；派发闸的错误信息与控制台提示仍能让用户知道原因。要彻底消除需引入「启动即冻结额度」的两阶段协议，超出本变更范围。
- 预检实现放在 `apps/billing/services/gate.py`（如 `preflight(owner, estimate_points, slot_kind, daily_seconds, daily_exhausted_only)`），只读、**不写 WalletEntry、不写槽位计数**；槽位用 `slot_available()` 只读比较，每日额度对非渲染任务只检查「已用完」（`used >= limit`）；复用 `check_daily_render`/`check_daily_render_exhausted`、`estimate_task_cost` + `yuan_to_points`、槽位计数。

## 决策 D3：needed/balance 放信封顶层，不进 data

渲染器对含 `detail` 的错误强制 `data=null`，只把其余键原样提到顶层（`apps/core/utils/renderers.py:60-78`）。因此视图响应体必须写成：

```python
resp = Response({
    "detail": f"积分余额不足，请充值后重试：{exc}",
    "reason": "insufficient_points",
    "needed": exc.needed,
    "balance": exc.balance,
}, status=402)
resp.business_code = 4001
```

若放进 `data: {"needed": ...}`，会被渲染器丢弃。前端 `billingErrorOf` 读顶层 `body.needed/body.balance`，修复后无需改动。

`HTTP_TO_CODE` 增加 `402: CODE_INSUFFICIENT_POINTS (4001)` 作为默认值；每日额度端点必须显式 `response.business_code = 4029`。理由：402 家族里 4001 是绝大多数；默认映射保证遗漏时不至于落到 4000，而 4029 需要明确语义，允许显式覆盖（既有的 `business_code` 机制已支持 4003）。

## 决策 D4：AIProvider 暴露费率，而不是暴露内部计价配置

`SERVICE_FEE_PER_CALL` 是部署级配置（`_price_points_of` 仅对 custom 供应商返回值），不含供应商 Key/成本。AIProvider 读序列化增加只读 `service_fee_per_call`：

- `visibility=platform` → `null`（按用量计价，无固定服务费）
- `visibility=custom` → `SERVICE_FEE_PER_CALL`（int 分/次，默认 0）

不新增 AgentConfig 链注解字段：前端已用 `AIProvider.visibility` + provider 列表推导 source；运行期 `annotate_chain_with_source` 的 source/price 标注按 `ai-gateway/credentials` 既有要求写任务/事件，不受本变更影响。

## 决策 D5：校验文案用显式中文，不改全局 LANGUAGE_CODE

全局语言切换会影响 admin、DRF 内置错误与所有历史接口，风险远大于收益。`WalletAdjustSerializer` 的三个字段显式传 `error_messages`：

```python
amount = serializers.IntegerField(error_messages={
    "required": "请填写调整额", "invalid": "调整额必须为整数",
})
note = serializers.CharField(max_length=200, allow_blank=False, error_messages={
    "required": "请填写调整原因", "blank": "请填写调整原因",
    "max_length": "调整原因不能超过 200 字",
})
```

`validate_amount` 保留「调整额不可为 0」。前端 `getErrorMessage` 字段错误优先，修复后中文界面不再出现英文。

## 测试策略

- 渲染器单测：无 `business_code` 的 402 → 信封 `code=4001`；显式 4029 覆盖；needed/balance 顶层、`data=null`。
- assistant 用例：余额不足响应 `code=4001`、`reason`、`needed/balance` 数值与 `InsufficientPoints` 一致，无 hold 行。
- start 用例：余额 0 → 402 4001，Play 仍 DRAFT，无 outline TaskRecord；每日超限覆盖 → 402 4029，Play 仍 DRAFT；正常启动 → OUTLINING + outline TaskRecord；非计费失败（无分集/非 DRAFT/冻结）行为不变。
- provider 序列化：platform → `service_fee_per_call=null`；custom + `SERVICE_FEE_PER_CALL=5` → 5；普通用户可读、不泄露 Key。
- adjust：缺 note / 空白 note / 0 / 非整数 → 中文 `data.errors`。
- 回归：既有 billing 钱包/派发闸/计费测试全绿；`openspec validate`。

## 风险

- 低：字段为增量，前端已兼容旧响应；start 预检只加读路径。
- 中：start 预检与派发的竞态（D2 已登记）；AI 槽位「排队 vs FAILED」的 spec 差异留待另案。