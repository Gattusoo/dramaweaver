# Design: 信任分级与渐进自主

## D1 信任分累积（反刷分）

- 置信度事件：提案被 apply（用户显式 apply 或自动应用）→ +`TRUST_STEP_APPLY`（0.02）；
  提案被 discard 或置 STALE → -`TRUST_STEP_DISCARD`（0.01）。夹紧 [0,1]，默认起点 0.5。
- **反刷分**：信任分挂在"提案→用户"关系上（提案创建者=被辅助的用户），apply/discard 由
  **提案创建者本人**的记录加分；其他成员 apply 不给非创建者加分。单用户对自己会话的
  提案 apply 也计（自动信任建立路径），但 discard 同步扣分使净刷分为零——刷分上限
  即 +0.02/提案且提案本身要过版本一致性（STALE 概率高）。
- 累积幂等：同一提案多次状态变迁只计首次迁移（apply 后状态非 PENDING，重复事件不触发）。
- level 分档：score <0.3 cautious / 0.3-0.7 standard / >0.7 trusted（展示字段，无行为差异）。

## D2 置信度来源

- 唯一确定性来源：`proposal.payload.confidence`（0-1）。多方案竞争择优路径已在
  decision.score（0-100）中产出——落提案时换算 `/100` 写入 payload.confidence。
- 普通单路径提案无 confidence → 不自动批准（宁可保守）。
- SHOT_DELETE / 提案含删除语义 → 排除（不可逆操作不自动化）。

## D3 自动批准判定

```
should_auto_approve(user, proposal):
  开关 ENABLE_PROGRESSIVE_AUTONOMY 开启
  且 proposal.payload.confidence >= AUTO_APPROVE_MIN_CONFIDENCE (0.8)
  且 trust_score(user) >= auto_approve_threshold (settings 默认 0.8)
  且 proposal.kind != SHOT_DELETE
```

- 入口在 `create_proposal`（提案创建即评估）；通过则直接走 `apply_proposal`
  （复用全部既有校验：状态门禁/过期/版本一致性/权限）。被状态门禁拒 → 保持
  PENDING（降级待处理）；因过期被拒 → 按既有过期语义置 STALE（不降级——
  过期提案本来就不该再应用）。
- 自动应用标记：`payload.auto_applied = true`（提案 status=APPLIED + payload
  标记；序列化器原样回显 payload）。
- 信任分照常累积（正反馈：好的自动应用 → 更高信任 → 更宽的自动化边界）。

## D4 降级判据端点

- `GET /api/assistant/realtime/config/`：`{enabled, mode}`。enabled=开关值；
  mode = enabled ? "ws" : "polling"。前端据此选择连接策略，WS 失败自行 fallback
  （客户端行为，登记前端消费清单）。
- 不加协议层心跳帧（Consumer 空批静默轮询已是服务端存活信号；加帧会破坏既有客户端兼容）。

## D5 开关与配置

- `ENABLE_PROGRESSIVE_AUTONOMY` 默认 false（关闭时提案照旧 PENDING，零行为变化）
- `AUTO_APPROVE_MIN_CONFIDENCE=0.8` / `TRUST_DEFAULT_THRESHOLD=0.8`
- `TRUST_STEP_APPLY=0.02` / `TRUST_STEP_DISCARD=0.01` / `TRUST_INITIAL_SCORE=0.5`
- 全部进 settings + env.example；FeatureFlagWiring 模式测试
