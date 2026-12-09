# Proposal: Agent成熟度升级 - 对标Harness Agent框架 + 短剧Agent独特需求

> ❄️ **冻结（2026-12-07）**：MVP 期间主计划剩余 56 项（Phase 4/5、结果指标、企业扩展期）暂停推进；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后按「成片贡献导向」重排。见 D-032。

## Why

当前短剧agent已具备harness agent的核心能力（工具调用、韧性层、预算控制、可观测性），基础架构相当成熟。但对比业界成熟框架（LangChain、AutoGPT、Claude Code、Pi Agent等），在**高级认知能力**方面存在10个关键差距，限制了agent处理复杂任务的能力。

同时，短剧agent作为垂直领域工具，具有**独特的创作需求**，需要专门设计以区别于通用Coding Agent。

通过系统化补齐这些差距，并设计短剧agent的独特功能，可将agent从"能执行任务"提升到"智能完成任务"，显著提升用户体验和任务完成质量。

## What Changes

本变更分为**三个维度**，按优先级分为三期实施：

### 维度1：通用Agent能力（对标Harness框架）- 10个能力

#### 短期优化（1-3个月）- P0

1. **简化记忆系统** (memory-system)
   - 对齐Claude Code和Pi Agent的设计：简单文件记忆 + 会话上下文
   - 项目级记忆文件：类似AGENTS.md/CLAUDE.md，存储创作约定、用户偏好
   - 会话上下文：依赖模型长上下文窗口（Claude 200k），工具结果直接放在会话中
   - 设计原则：不引入工作内存、任务历史数据库、实体关系存储、向量检索

2. **树状会话历史** (tree-session) ⭐ 学习Pi Agent
   - 会话存储为树结构，而非线性
   - 支持从任何点创建分支并继续
   - 分支摘要：切换分支时自动摘要，保留被放弃分支的工作
   - 导航命令：/tree浏览历史，/fork创建分支

3. **可自定义上下文压缩** (compaction) ⭐ 学习Pi Agent
   - 自动压缩：接近上下文限制时触发
   - 手动压缩：用户可主动触发
   - 可配置策略：topic-based、code-aware等
   - 保留原始条目：压缩只影响发送给LLM的内容

4. **引入规划能力** (planning)
   - 任务分解：将复杂目标拆解为子任务（Plan-and-Solve）
   - 动态规划：根据执行结果调整计划（ReAct、Reflexion）
   - 反思机制：执行失败后自我反思，修正策略

5. **完善评估体系** (evaluation)
   - 任务完成率追踪
   - 用户满意度指标（提案接受率）
   - 成本/延迟基准测试
   - 工具调用成功率统计
   - 安全评估（Prompt注入防御）

#### 中期优化（3-6个月）- P1

6. **多Agent协作** (multi-agent)
   - 角色分工：编剧Agent、审稿Agent、导演Agent
   - 协作协议：Agent间通信、任务传递、结果整合
   - 竞争机制：多个Agent生成方案，择优采纳
   - 专家系统：特定领域专家Agent（如"悬疑节奏专家"）

7. **经验学习机制** (learning)
   - 技能库：积累可复用的成功经验模板
   - 经验学习：从历史成功/失败中学习（ExpeL）
   - 策略优化：基于反馈优化Prompt/工具使用策略
   - A/B测试：不同策略对比，自动选择更优方案

8. **多模态能力** (multimodal)
   - 视觉理解：理解生成的图片/视频内容（GPT-4V、Claude Vision）
   - 多模态推理：结合文本和图像进行推理
   - 视觉反馈：根据生成结果调整Prompt
   - 跨模态生成：文本→图像→视频的连贯生成

#### 长期优化（6-12个月）- P2

9. **工具生态建设** (tool-ecosystem)
   - 工具市场：动态发现和加载新工具
   - 工具组合：工具链式调用（Tool Chaining）
   - 外部集成：Web搜索、API、数据库、文件系统
   - 自定义工具：用户可定义新工具

10. **成本优化策略** (cost-optimization)
    - 动态模型选择：简单任务用小模型，复杂任务用大模型
    - 智能缓存：相同/相似请求的结果缓存
    - 批量处理：合并多个请求，降低单位成本
    - 成本预测：任务执行前预测成本，超预算时提前终止

### 维度2：短剧Agent独特需求 - 7大核心需求

#### P0 - 立即实施（1-2个月）

11. **提案预览** (proposal-preview)
    - 应用提案前查看具体影响
    - 显示before/after对比
    - 显示受影响资产和成本估算
    - 用户体验提升大，实施成本低

12. **成本预测** (cost-prediction)
    - 生成资产前预测费用
    - 显示成本分解（图片、音频、视频）
    - 显示预算剩余
    - 避免意外费用，实施成本低

13. **Agent辅助审查** (agent-assisted-review)
    - 主观判断：剧情逻辑、对白质量、节奏、情感
    - 补充确定性规则的不足
    - 提升审查质量，实施成本中

#### P1 - 中期实施（3-6个月）

14. **提案树** (proposal-tree)
    - 支持多个方案对比
    - 提案间父子关系
    - 方案组合和选择
    - 支持创意探索，实施成本中

15. **多方案生成** (multi-solution-generation)
    - 一次生成3个不同方案
    - 支持风格多样性（快节奏/慢热/喜剧）
    - 提升创意多样性，实施成本中

16. **版本分支** (script-versioning)
    - 剧本版本分支支持
    - 角色版本管理
    - 自动影响分析
    - 支持复杂创作流程，实施成本高

#### P2 - 长期实施（6-12个月）

17. **灵感库** (inspiration-library)
    - 积累创意灵感
    - 分类管理（剧情反转、对白、场景）
    - 用户评分和使用统计
    - 长期创意资产，实施成本高

18. **协作审查** (collaborative-review)
    - Agent与用户共同改进审查标准
    - 审查报告汇总
    - 团队协作支持
    - 实施成本高

### 维度3：短剧Agent独有架构 - 3个核心系统

19. **流水线集成增强** (pipeline-integration)
    - Agent感知的流水线控制
    - 智能任务调度（成本/优先级）
    - 流水线断点恢复
    - 与state_machine + dispatcher紧密耦合

20. **多模态资产生成优化** (asset-generation-optimization)
    - 资产生成策略优化（批量、成本、质量、一致性）
    - 资产版本对比
    - 资产生成预览（低成本预览）

21. **成本控制增强** (cost-control-enhancement)
    - 成本预测和优化建议
    - 成本告警机制
    - 成本优化报告

## Non-goals

- 不替换现有的流水线引擎（state_machine + dispatcher）
- 不改变现有的提案审核机制（人工确认流程）
- 不引入ASGI/WebSocket（保持WSGI + 长轮询架构）
- 不做token级流式输出（保持块级推送）
- 不实现所有21个能力，按优先级分期交付

## Capabilities

### New Capabilities - 通用Agent能力（对标Harness框架）

#### P0 - 短期（1-3个月）

- assistant/memory-system：项目级记忆文件（AGENTS.md风格）+ 会话上下文
- assistant/tree-session：树状会话历史 + 分支摘要
- assistant/compaction：可自定义上下文压缩
- assistant/planning：任务分解 + 动态规划 + 反思机制
- assistant/evaluation：性能基准 + 质量评估 + 安全测试

#### P1 - 中期（3-6个月）

- assistant/multi-agent：角色分工 + 协作协议 + 专家系统
- assistant/learning：技能库 + 经验学习 + 策略优化
- assistant/multimodal：视觉理解 + 多模态推理 + 视觉反馈

#### P2 - 长期（6-12个月）

- assistant/tool-ecosystem：工具市场 + 工具组合 + 外部集成
- assistant/cost-optimization：动态模型选择 + 智能缓存 + 成本预测

### New Capabilities - 短剧Agent独特需求

#### P0 - 立即实施（1-2个月）

- assistant/proposal-preview：提案预览（before/after对比、成本估算）
- assistant/cost-prediction：成本预测（生成前费用估算）
- assistant/agent-assisted-review：Agent辅助审查（主观判断）

#### P1 - 中期实施（3-6个月）

- assistant/proposal-tree：提案树（多方案对比、父子关系）
- assistant/multi-solution-generation：多方案生成（3个不同方案）
- assistant/script-versioning：剧本版本分支（版本管理、影响分析）

#### P2 - 长期实施（6-12个月）

- assistant/inspiration-library：灵感库（创意积累、分类管理）
- assistant/collaborative-review：协作审查（Agent与用户共同改进）

### New Capabilities - 短剧Agent独有架构

- assistant/pipeline-integration：流水线集成增强（Agent感知、智能调度、断点恢复）
- assistant/asset-generation-optimization：资产生成优化（策略、版本对比、预览）
- assistant/cost-control-enhancement：成本控制增强（预测、告警、报告）

### Modified Capabilities

- assistant/session：集成规划循环、多Agent协调、树状历史、提案预览
- assistant/memory：简化为项目级记忆文件（AGENTS.md风格）+ 会话上下文
- assistant/context：新增可自定义的Compaction和Branch Summarization
- assistant/proposal：新增提案预览、提案树、多方案生成
- ai-gateway/tool-calling：支持工具链式调用、动态工具加载
- data-model：新增评估指标、计划、提案树等模型

## Impact

### 代码影响

- **P0（通用Agent能力）**：
  - apps/creation/assistant/：新增 project_memory.py、tree_session.py、compaction.py、planning.py、evaluation.py
  - 数据库：新增 EvaluationMetric、Plan 等模型
  - 会话存储：升级为树状结构（JSONL格式）

- **P0（短剧独特需求）**：
  - apps/creation/assistant/：新增 proposal_preview.py、cost_prediction.py、agent_review.py
  - apps/creation/assistant/proposals.py：增强提案预览功能
  - apps/creation/pipeline/：增强Agent感知的流水线控制

- **P1（通用Agent能力）**：
  - apps/creation/assistant/：新增 agents/、skills.py、multimodal.py
  - apps/ai_gateway/：新增视觉模型适配器

- **P1（短剧独特需求）**：
  - apps/creation/assistant/：新增 proposal_tree.py、multi_solution.py、script_versioning.py
  - apps/creation/models/：新增 ScriptVersion、CharacterVersion 模型

- **P2（通用Agent能力 + 短剧独特需求）**：
  - apps/creation/assistant/：新增 marketplace.py、collaboration.py、cache.py、inspiration.py
  - apps/ai_gateway/：新增成本预测、模型选择优化
  - 基础设施：引入缓存层（Redis Cache）

### 依赖新增

- **P0**：无新增依赖（使用Django ORM + SQLite/PostgreSQL普通查询）
- **P1**：openai/anthropic视觉API、networkx（可选）
- **P2**：websockets（如需升级ASGI）、Redis（已有）

### 性能影响

- **正向**：
  - 工作内存减少重复调用（预计降低30%成本）
  - 规划能力提高任务完成率（预计提升20%成功率）
  - 缓存策略降低延迟（预计减少50%响应时间）
  - 提案预览减少误操作（提升用户体验）
  - 成本预测避免意外费用（提升成本可控性）

- **负向**：
  - 多Agent协作增加2-3x成本（仅复杂任务启用）
  - 视觉理解增加500-1000ms延迟（仅图片相关任务）
  - 提案树增加存储空间（可接受）

### 前端影响

前端规划不在后端仓库维护，统一落前端仓库 openspec 根（`D:\pythonproject\shortplayweb\openspec`）：

- P0 消费（提案预览面板、plan/tot 事件消费）：`frontend-assistant-p0-consumption`
- P1/P2 消费（多Agent协作可视化、多方案对比面板、实时协作UI）：`frontend-assistant-p1-p2-consumption`

## References

### 通用Agent框架

- LangChain Agents: https://python.langchain.com/docs/modules/agents/
- AutoGPT: https://github.com/Significant-Gravitas/AutoGPT
- Claude Code: https://github.com/anthropics/claude-code
- Pi Agent: https://pi.dev
- ReAct: https://arxiv.org/abs/2210.03629
- Reflexion: https://arxiv.org/abs/2303.11366
- Tree of Thoughts: https://arxiv.org/abs/2305.10601
- ExpeL: https://arxiv.org/abs/2308.10144
- Voyager: https://arxiv.org/abs/2305.16291
- LLMLingua: https://arxiv.org/abs/2310.05736

### 短剧Agent独特需求

- 短剧Agent独特需求设计：docs/research/shortplay-agent-unique-needs.md
- Harness架构对比研究：docs/research/harness-architecture-comparison.md

## Migration Path

### Phase 1: P0 - 短期（1-3个月）

**目标**：提升agent的核心认知能力 + 短剧独特需求基础功能

**交付物**：
1. 通用Agent能力：
   - 项目记忆文件系统
   - 树状会话历史
   - 上下文压缩
   - 规划引擎
   - 评估框架

2. 短剧独特需求：
   - 提案预览（before/after对比、成本估算）
   - 成本预测（生成前费用估算）
   - Agent辅助审查（主观判断）

**验收标准**：
- [ ] Agent能记住当前任务的中间结果，跨工具调用共享
- [ ] Agent能查询最近的任务历史作为参考
- [ ] Agent能将复杂目标分解为子任务并执行
- [ ] Agent能在工具调用失败后反思并调整策略
- [ ] 评估看板展示完成率、满意度、成本等指标
- [ ] 提案预览显示before/after对比和成本估算
- [ ] 成本预测准确率>80%
- [ ] Agent辅助审查覆盖剧情逻辑、对白质量、节奏、情感

### Phase 2: P1 - 中期（3-6个月）

**状态（2026-11-14）**：✅ 后端实现完成（53/53 任务），已拆分为四个变更并归档：
`2026-11-14-backend-multi-agent`、`2026-11-14-backend-learning`、`2026-11-14-backend-multimodal`、
`2026-11-14-backend-proposal-tree-versions`。前端消费规划见 `shortplayweb/openspec` 的
`frontend-assistant-p1-p2-consumption`。下列验收标准中涉及真实模型效果的条目仍待真实环境验证（见 tasks.md「真实环境验证待用户」）。

**目标**：引入多Agent协作 + 短剧创意探索功能

**交付物**：
1. 通用Agent能力：
   - 编剧/审稿/导演三个专家Agent
   - Agent间协作协议
   - 技能库（可复用经验模板）
   - 经验学习机制
   - 视觉理解能力

2. 短剧独特需求：
   - 提案树（多方案对比）
   - 多方案生成（3个不同方案）
   - 剧本版本分支
   - 角色版本管理

**验收标准**（功能项已交付；"效果"类结论待真实模型环境验证）：
- [x] 复杂任务可由多个专家Agent协作完成 —— `multi_agent.py`（Coordinator/Critic/角色Agent + 只读工具白名单 + 成本上限），`POST .../collaborate`，`ENABLE_MULTI_AGENT`/`ENABLE_AGENT_COLLABORATION` 灰度
- [x] Agent能从历史成功案例中学习并复用经验 —— `learning.py`（Laplace 置信度技能库、经验抽取、A/B 实验、策略优化），`seed_skill_library` 50 条模板，`ENABLE_LEARNING`/`ENABLE_SKILL_LIBRARY` 灰度
- [x] Agent能"看懂"生成的图片，判断是否符合剧本要求 —— `vision.py` + `ai_gateway.vision()`（OpenAI/Anthropic 视觉块），`review_asset` / `analyze_generated_image` 工具，图片生成后写入 `metadata.quality`，`ENABLE_MULTIMODAL`/`ENABLE_VISION_UNDERSTANDING` 灰度
- [x] 提案树支持多个方案对比和选择 —— `AssistantProposal.parent/alternative_group/alternative_label` + `proposal_tree`/`alternatives_of`/`compare_proposals`/`apply_selected` 与 `tree`/`compare`/`select` 接口
- [x] 多方案生成返回3个不同风格的方案 —— `variants.py`（节奏/基调/结构/结局四轴，difflib 相似度 0.7 去重，`propose_multiple` 工具），`ENABLE_MULTI_PROPOSAL` 灰度
- [x] 剧本版本分支支持并行创作 —— `script_versions.py` + `ScriptVersion`/`CharacterVersion`（分支快照、unified diff、三方合并、角色版本影响分析）及 REST 接口
- [ ] 效果类指标（方案多样性、审查采纳率、协作任务完成率等）待真实环境与真实模型验证后回填

### Phase 3: P2 - 长期（6-12个月）

**目标**：建设工具生态 + 短剧创意资产积累

**交付物**：
1. 通用Agent能力：
   - 工具市场
   - 实时协作
   - 智能缓存
   - 成本预测和优化
   - 性能优化

2. 短剧独特需求：
   - 灵感库（创意积累）
   - 协作审查（Agent与用户共同改进）
   - 流水线集成增强
   - 资产生成优化
   - 成本控制增强

**验收标准**：
- [ ] 工具市场上线，有10+社区贡献工具
- [ ] 支持Agent执行过程中实时介入
- [ ] 缓存命中率>30%，平均响应时间降低50%
- [ ] 成本预测准确率>80%，超预算任务提前终止
- [ ] 灵感库积累100+创意灵感
- [ ] 协作审查形成团队审查规范
- [ ] 流水线Agent感知控制上线
- [ ] 资产生成策略优化降低成本30%

## Success Metrics

### 技术指标

- **任务完成率**：从当前60%提升到85%
- **平均成本/任务**：降低30%（通过缓存和模型优化）
- **平均响应时间**：降低40%（通过缓存和批量处理）
- **工具调用成功率**：从80%提升到95%（通过规划和反思）
- **用户满意度**：提案接受率从70%提升到90%

### 短剧创作指标

- **提案预览使用率**：>80%（用户在应用提案前查看预览）
- **成本预测准确率**：>80%（预测费用与实际费用偏差<20%）
- **多方案生成使用率**：>50%（用户使用多方案功能）
- **Agent辅助审查采纳率**：>70%（用户采纳Agent的审查建议）
- **灵感库使用率**：>60%（用户使用灵感库功能）

### 业务指标

- **用户留存率**：提升20%（更好的体验）
- **日均任务量**：增长3x（处理更复杂的任务）
- **付费转化率**：提升15%（高级功能吸引力）
- **NPS评分**：从40提升到60

### 质量指标

- **剧本质量评分**：人工评估提升25%
- **创意多样性**：生成的方案多样性提升40%
- **错误率**：降低50%（通过反思和学习）
- **安全性**：Prompt注入防御成功率>99%
- **成本可控性**：超预算任务提前终止率>95%
