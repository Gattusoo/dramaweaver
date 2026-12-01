# Tasks

> 主计划 3.2.5 / 3.2.6 / 3.2.12（三组提前实施第 2 组）。3.2.1-3.2.4 已由 realtime-events 交付；3.2.10/3.2.11 压测留真实环境。

## 1. 模型与迁移

- [x] 1.1 `TrustLevel`（user OneToOne 唯一 / trust_score 0-1 默认 0.5 / auto_approve_threshold 可空-取 settings / updated_at；表 shortplay_trust_level）；迁移 `0023` + `0024`（FK unique → OneToOne，消 W342）已应用 + `makemigrations --check` 干净；验证：可建可查、user 唯一约束生效。

## 2. 信任分累积（3.2.5）

- [x] 2.1 `trust.py`（新）：`trust_level_of(user)`（读取或初始化）、`record_outcome(user, event)`（apply→+TRUST_STEP_APPLY / discard|stale→-TRUST_STEP_DISCARD，幂等：仅 PENDING→终态迁移计一次，夹紧 [0,1]）、`should_auto_approve(user, proposal)`（design D3 四条件）；验证：TrustAccumulationTests 6 组（加分/扣分/幂等/夹紧/分档/行级阈值）全绿。
- [x] 2.2 `GET /api/assistant/trust/`（AssistantTrustViewSet）：本人 `{trust_score, auto_approve_threshold, level}`；验证：无记录返回默认不落库 / 累积值回读 / 未认证 401 三组用例全绿。

## 3. 渐进自主（3.2.6）

- [x] 3.1 `proposals.apply_proposal` 信任分埋点：APPLIED 终态迁移时 `record_outcome(creator, "apply")`；`discard_proposal` 与 STALE 置位处 `record_outcome(creator, "discard")`；验证：apply/discard 后分数变动断言全绿。
- [x] 3.2 `create_proposal` 入口接 `should_auto_approve`：满足条件直接走 `apply_proposal(auto_applied=True)`（复用全部校验，门禁拒降级 PENDING、过期拒置 STALE），payload 带 `auto_applied` 标记（仅自动路径，手动 apply 不标）；`ENABLE_PROGRESSIVE_AUTONOMY` 默认 false；验证：AutoApproveMatrixTests 8 组（自动应用+标记 / 无置信度 PENDING / SHOT_DELETE 排除 / 开关关零变化 / 低信任 PENDING / 手动 apply 不标 / 门禁拒降级 / 过期置 STALE）全绿。
- [x] 3.3 竞争择优 confidence：`variants.score_variants`（复用 CriticAgent.review_task + parse_critic_feedback，ENABLE_AGENT_COMPETITION 开启时每方案审稿一次）→ `create_alternative_proposals` 组内最高分独占 `payload.confidence`（/100，防循环序早到者抢先应用致高分方案过期）；竞争协作文本路径不落提案（角色只读白名单）——confidence 落库点收窄为多方案路径；验证：CompetitiveScoringTests 5 组（最优独占 / 最优自动应用兄弟保持 PENDING / 开关关零调用 / 打分写入 / 不可解析保持 None）全绿。

## 4. 降级判据（3.2.12）

- [x] 4.1 `GET /api/assistant/realtime/config/`（AssistantRealtimeConfigViewSet，显式 path 独立于 ws 路由）→ `{enabled, mode}`（认证用户；不受 ENABLE_REALTIME_EVENTS 限制）；验证：开 ws / 关 polling / 未认证 401 三组用例全绿。

## 5. 配置、文档与验收

- [x] 5.1 六键进 settings + env.example（`ENABLE_PROGRESSIVE_AUTONOMY` 默认 false / `AUTO_APPROVE_MIN_CONFIDENCE=0.8` / `TRUST_DEFAULT_THRESHOLD=0.8` / `TRUST_STEP_APPLY=0.02` / `TRUST_STEP_DISCARD=0.01` / `TRUST_INITIAL_SCORE=0.5`）；`ENABLE_PROGRESSIVE_AUTONOMY` 已从 removed-flags 列表解禁（dvadmin test_config）；TrustFlagWiringTests（默认值 + 模板含键）全绿。
- [x] 5.2 docs/API.md：信任分级与渐进自主小节（trust 端点/自动批准四条件/失败降级语义/删除类排除/auto_applied 标记）、realtime/config 端点、前端消费清单（启动探测/信任分展示/自动应用角标）；提案字段表补 `payload.confidence` / `payload.auto_applied`；工具表补 `propose_multiple` 竞争择优语义。
- [x] 5.3 回归：proposals / assistant / multi_agent 既有套件分批全绿（proposal_tree+multi_agent+config 91、assistant+realtime 86、trust+proposal_tree 73 含 stale 埋点）；全量套件 **1664 用例 OK（exit 0，1243s）**——1637 基线 + 27 新用例。
- [x] 5.4 验收：`openspec validate --strict` 通过；`validate --all` 全绿 **70/70**（realtime-events delta 已从 trust-level 文件拆出独立文件，capability 落点正确）；Django check + makemigrations --check 干净；主计划已同步（3.2.5/3.2.6/3.2.12 转已交付、199/314、企业期清单收敛至 3.2.10/3.2.11 压测）。
