# Proposal: 决策解释、反馈收集、灵感库与协作审查（Phase 3 可本地落地项收尾）

## Why

Phase 3 剩余未立项项中，四项不依赖多用户生态或规模化流量、本地单人即可验证落地：3.2.7 决策解释（协作择优时向用户说明"为什么选这个方案"）、3.2.8 反馈收集（用户对 Agent 决策的反馈入库并反哺后续轮次）、3.5.1 灵感库（创意灵感的保存/检索/推荐/agent 自动沉淀）、3.5.2 协作审查（用户对审查结果的反馈影响后续审查权重）。纯指标型（语义缓存/压测/TrustLevel/3.4.6-7）与企业生态项（社区联网/专用适配器）继续留企业扩展期。

## What Changes

- **决策解释（3.2.7）**：`CoordinatorAgent.coordinate` 竞争择优时生成结构化决策解释（选中候选索引/风格/总分/各候选对比/择优依据），落 AgentCommunication COORDINATION 事件并附在协作结果 `decision` 字段——最终输出文本由 director 整合时附带"方案选择说明"段（无额外模型调用，解释从已有打分数据确定性生成）。
- **反馈收集（3.2.8）**：`AgentFeedback` 模型（session FK/user FK/turn TaskRecord FK/decision 引用/rating 1-5/comment）；`POST /api/assistant/sessions/{id}/feedback/`（轮次结束后提交，对最近协作轮的择优决策评分）；反馈写入后注入该会话后续轮次的 system prompt 反馈段（"用户对上次择优的反馈：…"），影响后续协作的风格偏好与择优倾向（确定性注入，不训练模型）。
- **灵感库（3.5.1）**：`Inspiration` 模型（play FK 可空=全局/user FK/category TextChoices plot_twist|dialogue|scene|character|other/content ≤2000/source=manual|agent/rating 1-5 默认 3/used_count）；助手工具 `inspiration_save` / `inspiration_search`（关键词命中+评分加权排序，条数上限）+ `inspiration_recommend`（按当前会话最近用户消息关键词推荐相关灵感，相关性=关键词命中数，>0 即推荐）；REST `/api/inspirations/`（ModelViewSet：全局+本剧可见，写需本剧写权限，agent 自动保存走工具通道）；`used_count` 在 search 命中并被 agent 引用时 +1（工具显式标记 `mark_used=true`）。
- **协作审查（3.5.2）**：`ReviewFeedback` 模型（review_log FK 可空/episode FK/user FK/rating 1-5/issues_feedback JSON——逐条 issue 的 agree/disagree/suggestion）；`POST /api/assistant/review/feedback/`（对审查报告提交反馈）；审查权重学习：`review_episode_llm` 的 prompt 注入段携带"近期用户反馈统计"（哪些维度的 issue 被用户标记 disagree 多则提示审查在该维度放宽、agree 多则维持严格）——确定性统计注入，反馈趋势可经 `GET /api/assistant/review/feedback/trends/` 查询（按维度聚合 agree/disagree 计数）。

## 覆盖与延后（Phase 3 子项映射）

本变更实施：3.2.7、3.2.8、3.5.1（3.5.1.1–3.5.1.7 全部七项）、3.5.2（3.5.2.1–3.5.2.6 全部六项，其中 3.5.2.5 团队审查规范以"反馈趋势按剧聚合、剧内成员可查"形态交付——多人共享审查标准的本地等价）。

延后至企业扩展期：3.2.5/3.2.6 TrustLevel 渐进自主（多用户信任分）、3.2.10–3.2.12 规模化、3.3 指标型成本优化、3.4.6/3.4.7 指标验证、3.5.3 资产侧。主计划 Phase 3 明细按双轨决议以规划表为准。

## Capabilities

### New Capabilities

- `assistant/agent-feedback`：协作决策解释的生成与披露、用户反馈收集与后续轮次注入。
- `assistant/inspiration`：灵感库实体、agent 工具（保存/检索/推荐）、REST 管理、使用计数。
- `assistant/review-feedback`：审查反馈收集、维度权重统计注入、反馈趋势查询。

### Modified Capabilities

- `assistant/multi-agent`（+1）：竞争择优 SHALL 生成结构化决策解释并随协作结果披露。

## Impact

- **代码**：`apps/creation/assistant/{models.py（AgentFeedback/Inspiration/ReviewFeedback 三模型）, multi_agent.py（决策解释生成）, runner.py（反馈段注入）, tools.py（inspiration_* 三工具）, agent_review.py（权重统计注入）, views.py（feedback/review-feedback/inspirations 端点）, serializers.py}`、迁移 `0021`、settings 开关 `ENABLE_INSPIRATION_LIBRARY`（默认关；反馈收集与决策解释无开关——挂在既有 ENABLE_MULTI_AGENT 语义下）。
- **API**：`/api/assistant/sessions/{id}/feedback/`、`/api/inspirations/`、`/api/assistant/review/feedback/`、`/api/assistant/review/feedback/trends/`。
- **依赖**：不新增。
- **安全**：反馈与灵感内容长度上限；灵感库按 play 隔离（全局条目只读共享）；审查反馈仅本剧成员可提交。
- **前端边界**：反馈表单/灵感库 UI 归 `shortplayweb/openspec`，本仓库登记 API 契约。
