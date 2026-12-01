# Design: 决策解释、反馈收集、灵感库与协作审查

## Context

协作现状：`CoordinatorAgent.coordinate` 竞争模式 `_pick_best` 按总分 max 择优，选中信息落 COORDINATION 事件（selected_candidate/style/candidates 对比）但**不进最终输出**——用户只看到 director 整合后的文本，不知道"为什么是这个方案"。审查现状：`review_report` = 确定性 + LLM 主观合并，`ReviewLog` 记录人工审核决定（APPROVED/REJECTED/MODIFIED），但**审查报告本身的反馈通道不存在**——用户觉得"审查报的这条不对"无处可说，审查标准也不随反馈调整。灵感现状：无任何存储——好创意散落在会话历史里，跨会话不可检索。

既有资产：`SkillLibrary`（scope GLOBAL/PLAY + 触发条件 + 置信度）是"怎么做"的经验，`Inspiration` 是"用什么"的素材——语义正交不合并；`MemoryRecord`（L3 结构化记忆）是本剧工作记忆，灵感库是创作素材库，同样正交。`_throttle` 节流、`can_write_play` 权限、dvadmin 信封渲染均已就位。

## Goals / Non-Goals

**Goals**

- 决策解释零额外模型调用：从已有打分数据确定性生成。
- 反馈闭环短路径：反馈 → 存储 → 注入后续轮次（system prompt 段），无训练无微调。
- 灵感库三通道齐备：agent 工具（save/search/recommend）、REST、使用计数。
- 审查权重学习确定性：disagree 统计注入 prompt 提示段，可解释可回滚。

**Non-Goals**

- 不做反馈驱动的模型微调/权重训练（只做 prompt 注入）。
- 不做灵感库的向量语义检索（关键词命中 + 评分加权，与 MemoryRecord 检索同型）。
- 不做 TrustLevel/自动批准（企业期多用户）。
- 不做审查报告的 LLM 增强重写（3.5.2.4 报告增强以"反馈趋势附在报告尾部"形态交付）。

## Decisions

### D1. 决策解释（3.2.7）

- `coordinate` 竞争分支在 `_pick_best` 后构造 `decision` dict：
  ```python
  {"selected": best["index"], "style": best["style"], "score": best["score"],
   "comparison": [{"index": c["index"], "style": c["style"], "score": c.get("score")} ...],
   "reason": f"在 {len(candidates)} 个候选中，风格「{best['style']}」的方案总分最高"
             f"（{best['score']} 分，其余 {低分列表}）"}
  ```
  - `reason` 纯模板拼接（零 LLM）；无打分（全部 score=None）时 reason 说明"审稿未产出分数，取首个有产出的候选"。
- 披露三处：① COORDINATION 事件（既有 selected_candidate 事件扩为完整 decision）；② 协作返回值 `result["decision"]`（runner 落 `output_summary`）；③ director 任务文本追加"并在交付开头用两句话说明方案选择理由"——让最终用户可见的解释由 director 自然写出（一次模型调用内完成，不加调用）。
- 非竞争模式无择优，`decision=None` 不生成。

### D2. 反馈收集（3.2.8）

- `AgentFeedback`（`shortplay_agent_feedback`）：session FK CASCADE、user FK、turn FK TaskRecord SET_NULL（协作轮的 record）、rating 1-5、comment ≤500、created_at；unique (turn, user)——同轮重复反馈 upsert。
- `POST /api/assistant/sessions/{id}/feedback/` body `{turn?, rating, comment?}`：turn 缺省取该会话最近一个协作轮 record；仅会话属主可提交（协作是单人场景）；rating 必填。
- **注入**：`runner.system_prompt` 构造时查该会话最近 3 条 rating ≤2 或 comment 非空的反馈，拼"用户对近期协作的反馈：{rating}星 {comment}"段（无反馈空段）。择优倾向不写死规则——注入原始反馈让模型自行调整（与 L3 记忆注入同型，避免过度工程）。
- 反馈不进 `project.json` 导出（工作台 D3 边界：Agent 会话侧状态不导出）。

### D3. 灵感库（3.5.1）

- `Inspiration`（`shortplay_inspiration`）：play FK 可空（null=GLOBAL）、user FK（创建者）、category ∈ {plot_twist, dialogue, scene, character, other}、content ≤2000、source ∈ {manual, agent}、rating 1-5 默认 3、used_count ≥0、时间戳；索引 (play, category)。
- 可见性：GLOBAL 全员可读；PLAY 级本剧成员可读（`get_accessible_play_ids` 同型过滤）；写/删：本人或本剧写权限（GLOBAL 条目仅创建者与平台管理员可改）。
- 工具三件（`tool_specs()` 受 `ENABLE_INSPIRATION_LIBRARY` 过滤，默认关）：
  - `inspiration_save {category, content, rating?}`：play 级（ctx.play 必在，无 play 400）；source=agent。
  - `inspiration_search {keywords, category?, limit?}`：关键词命中（content/category icontains 任一）+ rating 加权排序（`score = 命中数 * 10 + rating`），limit ≤20 默认 5；GLOBAL+本剧合并。
  - `inspiration_recommend {text?}`：text 缺省取当前轮用户消息；对 content 做关键词提取（复用种子工具 text_keywords 同款 2-4 字符切分），命中数 >0 的灵感按命中数排序返回 ≤5 条；`mark_used` 参数（默认 false）对返回条目 used_count +1。
- REST `/api/inspirations/`：ModelViewSet（list/create/update/destroy）；list 支持 `?play=&category=&q=`；create 校验 play 归属与写权限；序列化器白名单（category/content/rating/play）。
- **与 SkillLibrary 分工**（写进 spec Purpose）：Skill=可复用方法论（怎么写），Inspiration=创意素材（写什么）；与 MemoryRecord 分工：记忆=本剧工作状态，灵感=跨剧可复用素材。

### D4. 协作审查（3.5.2）

- `ReviewFeedback`（`shortplay_review_feedback`）：episode FK CASCADE、review_log FK 可空 SET_NULL（关联人工审核记录时）、user FK、rating 1-5（对本次审查报告整体）、issues_feedback JSON（`[{issue_key, agree: bool, suggestion?}]`，issue_key=报告 issues 数组的稳定键：`det-{i}` / `{dimension}-{i}`）、created_at；unique (episode, user, review_log)——同报告重复反馈 upsert（review_log 为空时 unique 退化为 (episode, user) 单条）。
- `POST /api/assistant/review/feedback/` body `{episode, rating, issues_feedback?, review_log?}`：本剧成员可提交；issue_key 不校验存在性（报告不落库，键是位置性的，宽松接收）。
- **权重学习（确定性）**：`review_report` 生成时查本剧近 30 天 ReviewFeedback，统计各维度（issue_key 前缀）agree/disagree 计数，disagree ≥ agree 的维度注入 prompt 提示段："用户近期对「{dimension}」维度的审查意见多不认同（{disagree} 不认同 / {agree} 认同），该维度问题仅在明确时报告"。`REVIEW_PROMPT` 加可选 `{feedback_hint}` 占位（默认空串——无反馈时 prompt 与现状逐字节一致）。
- **趋势查询**：`GET /api/assistant/review/feedback/trends/?play_id=`：按维度聚合全剧 ReviewFeedback 的 agree/disagree 计数 + 最近 10 条反馈列表；本剧成员可读。3.5.2.4 报告增强：`review_report` 尾部附 `feedback_trends` 段（同聚合，无额外端点调用）。
- **3.5.2.5 团队规范本地形态**：趋势按剧聚合、剧内成员可查——多人共享审查标准的本地等价；跨剧共享规范留企业期。

### D5. 开关与配置

- `ENABLE_INSPIRATION_LIBRARY` 默认 False（工具零暴露 + REST 返回空集？否——REST 是用户自管理通道，开关只控 **agent 工具面**；REST 始终可用，与 skills API 同型）。
- 决策解释/反馈收集无新开关：挂 `ENABLE_MULTI_AGENT`（协作关闭时这些路径天然不可达）；审查反馈挂 `ENABLE_AGENT_REVIEW`（审查关闭时反馈端点 404）。
- 阈值：`INSPIRATION_SEARCH_LIMIT=20`、`INSPIRATION_RECOMMEND_LIMIT=5`、`FEEDBACK_PROMPT_RECENT=3`、`REVIEW_FEEDBACK_WINDOW_DAYS=30` 进 settings + env.example。

### D6. 测试策略

- 决策解释：竞争模式 decision 结构（含 comparison/reason）、无分时兜底文案、director 任务文本含说明指令、非竞争 decision=None。
- 反馈：upsert 幂等、非属主 403、注入段（低评分出现/无反馈空段）、不进导出。
- 灵感：工具三件（save 无 play 400、search 加权排序与 limit、recommend 关键词命中与 mark_used 计数）、REST 权限矩阵（GLOBAL/PLAY × 读/写）、开关关闭工具零暴露。
- 审查反馈：提交/重复 upsert、权重注入（disagree 多的维度出现在 prompt、无反馈时 prompt 与现状一致）、趋势聚合、报告附 trends。
- 回归：multi_agent/agent_review/runner 既有套件不回归；`FeatureFlagWiringTests` 覆盖新开关。

## Risks / Trade-offs

- **prompt 注入式学习是软约束**：模型可能不严格遵守放宽提示——接受（硬约束需训练，企业期议题）；注入内容确定性可审计。
- **issue_key 位置性脆弱**：报告顺序变化导致跨次反馈键错位——接受 v1（单用户场景反馈即时消费）；稳定键（内容哈希）留企业期。
- **灵感库无向量检索**：关键词命中对中文短文本够用（与 MemoryRecord 同验证过的型）；语义检索企业期与 3.3 一起做。
- **反馈数据量小**：本地单人反馈稀疏，统计窗口 30 天可能为空——空时零注入零行为变化，无害。
