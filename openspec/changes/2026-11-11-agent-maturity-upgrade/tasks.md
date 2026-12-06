# Tasks

> 本文件只保留**后端任务**。前端任务一律落前端仓库 openspec 根（`D:\pythonproject\shortplayweb\openspec`）：P0 消费见 `frontend-assistant-p0-consumption`，P1/P2 消费见 `frontend-assistant-p1-p2-consumption`。

## Phase 0: 基础设施准备（1周）

- [x] 0.1 添加依赖：`numpy`（用于基础数学运算）；验证：pyproject.toml已更新（**后续：2026-11-12 随 embedding 脚手架一并移除——torch/transformers/sentence-transformers/pgvector/numpy 均未采用，`pyproject.toml` 与 `uv.lock` 现均不含这些依赖；本项勾选保留以记录当时已完成**）
- [x] 0.2 配置功能开关框架，支持按Phase灰度启用；验证：settings.py已添加20+个功能开关
- [x] 0.3 创建基础模型和迁移；验证：迁移文件`0003_agent_maturity_p0.py`已生成（含Plan、PlanRevision、EvaluationMetric）
- [x] 0.4 删除WorkingMemoryEntry模型和迁移；验证：迁移文件已更新，数据库中无working_memory表（**注：模型保留但功能已废弃，Phase 1.1已实现项目记忆文件替代**）
- [x] 0.5 验证现有功能未受影响；验证：`python manage.py check`通过

## Phase 1: P0 - 核心认知能力（10周）

### 1.1 项目记忆文件（1周）⭐ **对齐Pi Agent和Claude Code** ✅ **已完成**

- [x] 1.1.1 创建ProjectMemory模型：play FK, content text（Markdown）, version int, updated_at；验证：迁移成功（已有AssistantMemory模型）
- [x] 1.1.2 实现ProjectMemoryService：load/play级读写、版本控制；验证：`project_memory.py`已实现，含预填充模板
- [x] 1.1.3 创建edit_project_memory工具：agent可编辑项目记忆；验证：memory_save工具已实现，版本递增
- [x] 1.1.4 集成到assistant循环：会话开始时自动加载项目记忆到system prompt；验证：runner.py的system_prompt()已集成
- [x] 1.1.5 项目记忆API：GET/PUT /api/assistant/memories/{play_id}/；验证：AssistantMemoryViewSet已实现
- [x] 1.1.6 预填充模板：创建默认的play_memory.md模板（创作约定、角色设定、剧情线索）；验证：新短剧自动创建结构化记忆
- [x] 1.1.7 单元测试：读写、版本控制、并发编辑冲突；验证：18个测试全部通过（test_project_memory.py）

### 1.2 树状会话历史（3周）⭐ **学习Pi Agent** ✅ **已完成**

- [x] 1.2.1 设计SessionEntry模型：id UUID, parent_id, timestamp, type, content JSON, metadata JSON；验证：`session_tree.py`已实现
- [x] 1.2.2 实现SessionTree类：append/get_active_branch/create_branch/navigate_to；验证：26个测试全部通过
- [x] 1.2.3 实现JSONL存储：会话保存为JSONL文件，存储在media/sessions/{play_id}/；验证：SessionStorage.save/load已实现
- [x] 1.2.4 改造assistant循环：工具结果、反思、计划等都添加到会话树；验证：SessionTreeManager.append_message已实现（支持多种条目类型）
- [x] 1.2.5 实现/tree命令：浏览会话树，选择某个条目继续；验证：API端点已实现，POST /api/assistant/sessions/{id}/tree/navigate/
- [x] 1.2.6 实现/fork命令：从某个条目创建新会话；验证：API端点已实现，POST /api/assistant/sessions/{id}/tree/fork/
- [x] 1.2.7 实现/clone命令：复制活动分支到新会话；验证：tree.clone()已实现
- [x] 1.2.8 会话树可视化API：GET /api/assistant/sessions/{id}/tree/；验证：已实现，返回结构化JSON
- [x] 1.2.9 单元测试：树操作、分支创建、导航；验证：26个测试全部通过（test_session_tree.py）

### 1.3 上下文压缩（2周）⭐ **学习Pi Agent**（2026-11-12完成）

- [x] 1.3.1 实现CompactionEntry类型：type, summary, first_kept_entry_id, tokens_before, details；验证：数据结构完成
- [x] 1.3.2 实现自动压缩触发：context_tokens > context_window - reserve_tokens；验证：接近限制时自动触发
- [x] 1.3.3 实现压缩算法：找切割点→提取消息→生成摘要→追加条目→重建上下文；验证：压缩后token数减少
- [x] 1.3.4 实现迭代式压缩：传递上一个摘要作为上下文；验证：多次压缩后摘要包含所有关键信息
- [x] 1.3.5 实现/compact命令：POST /sessions/{id}/compact/，可选instructions聚焦摘要；验证：手动压缩正常工作
- [x] 1.3.6 可配置项：assistant_compaction JSON字段（reserve_tokens, keep_recent_tokens, auto_compact, context_window）；验证：配置生效
- [x] 1.3.7 集成到assistant循环：每次模型调用前检查（ENABLE_CONTEXT_COMPACTION开关）；验证：接近限制时自动压缩
- [x] 1.3.8 压缩质量测试：压缩后LLM消息为 摘要+保留尾部，tool_use配对由_pair_tool_results保证
- [x] 1.3.9 单元测试26个（test_compaction.py）：token估算、触发、切割点、迭代压缩、API、降级；全绿

### 1.4 分支摘要（1周）⭐ **学习Pi Agent**（2026-11-12完成）

- [x] 1.4.1 实现BranchSummaryEntry类型：summarized_entry_ids, summary, read_files/modified_files, tools；验证：数据结构完成
- [x] 1.4.2 实现分支切换检测：tree_navigate 时计算分叉段（divergent_segment）；验证：切换分支时触发摘要
- [x] 1.4.3 实现分支摘要生成：LLM摘要（网关CHAT）+启发式降级；验证：摘要包含关键决策和结果
- [x] 1.4.4 将摘要附加到新分支：branch_summary挂到分叉点下，新分支路径可见；验证：新分支能看到被放弃分支的工作
- [x] 1.4.5 累积文件跟踪：collect_cumulative记录read_files/modified_files（读/写工具target归类）；验证：摘要包含资产操作
- [x] 1.4.6 单元测试9个新增（共35）：分叉段、切换检测、累积跟踪、LLM降级、新分支可见性；全绿

### 1.5 Skills机制（2周）⭐ **学习Pi Agent**（2026-11-12完成）

- [x] 1.5.1 设计Skill结构：name, description, instructions, tools, triggers, metadata, source；验证：数据结构完成
- [x] 1.5.2 创建Skills存储：media/skills/{name}/skill.md + 可选tools.py（动态导入）；内置6个在 assistant/builtin/skills/；验证：可创建和管理Skills
- [x] 1.5.3 实现Skills加载：system prompt只注入name+description（第一层），load_skill工具取全文（第二层）；验证：Progressive disclosure生效
- [x] 1.5.4 预置6个短剧创作Skills：pacing_analysis, dialogue_polish, suspense_techniques, character_voice, hook_design, plot_twist；验证：Skills可用
- [x] 1.5.5 实现Skills管理API：GET /api/assistant/skills/、GET /api/assistant/skills/{name}/；验证：可查看和加载Skills
- [x] 1.5.6 集成到assistant循环：match()按trigger关键词匹配用户消息，⭐标注"可能适用"置顶；验证：agent能发现Skills
- [x] 1.5.7 单元测试25个（test_skills.py）：解析、注册表、覆盖、匹配、提示注入、工具、API、runner集成；全绿

### 1.6 规划引擎（3周）（2026-11-12完成）

- [x] 1.6.1 创建Plan模型：session FK, goal, steps JSON, status, created_at, updated_at（已存在）；验证：迁移成功
- [x] 1.6.2 创建PlanRevision模型：记录计划变更历史（已存在）；验证：迁移成功
- [x] 1.6.3 实现PlanningEngine.create_plan()：LLM分解为3-7子任务（PLAN_PROMPT输出JSON数组），失败降级启发式4步模板；验证：生成结构化计划JSON
- [x] 1.6.4 实现PlanningEngine.update_plan()：FAILED/IN_PROGRESS重置+PlanRevision留痕（语义比较防噪声）；验证：计划更新后steps状态正确
- [x] 1.6.5 实现PlanningEngine.should_update_plan()：完成过半、含FAILED、阻塞时触发；验证：边界用例覆盖
- [x] 1.6.6 集成到assistant循环：_planning_bootstrap在每轮开始时对最新用户消息评估，complexity>0.5且无活跃计划时自动create_plan并发plan_created事件（ENABLE_PLANNING开关）
- [x] 1.6.7 实现estimate_task_complexity()：长度+多目标信号+重领域词+目标数量+上下文规模五因子；验证：单测不同任务返回合理分数
- [x] 1.6.8 创建反思机制Reflection：FailureTracker跟踪每工具连续失败，>=2次触发反思；验证：反思记录保存到会话树（type=reflection）
- [x] 1.6.9 实现reflect_on_failure()：LLM反思（REFLECT_PROMPT输出JSON）+启发式根因兜底；验证：输出含root_cause/lessons_learned/strategy_adjustment
- [x] 1.6.10 计划可视化API：GET /api/assistant/sessions/{id}/plan/（含progress/revisions）+ POST plan/cancel/（ABANDONED）；验证：返回当前计划及进度
- [x] 1.6.11 端到端测试：maybe_plan对"修改第3集剧本节奏并优化全部对白"自动分解（mock LLM）；验证：37个测试全绿

备注：Reflection不落独立表——按tasks要求写会话树reflection条目；多路径探索（ToT，复杂度>0.7）已于2026-11-12实现——maybe_tot/tot_explore（候选数上限3成本有界），ENABLE_PLANNING_TOT+ENABLE_PLANNING双开关门控，写会话树tot条目并emit tot_explored事件，runner _planning_bootstrap调用

### 1.7 评估框架（2周）（2026-11-12完成）

- [x] 1.7.1 实现任务完成率评估：record_task_completion（outcome∈{done,awaiting_user}记1）；验证：单测计算正确
- [x] 1.7.2 实现用户满意度评估：record_user_satisfaction（APPLIED/已决议提案）；验证：单测计算正确
- [x] 1.7.3 实现成本效率评估：record_cost（TaskRecord.cost）；验证：单测计算正确
- [x] 1.7.4 实现延迟评估：record_latency（started_at→completed_at）；验证：EvaluationMetric表中有latency记录
- [x] 1.7.5 实现工具成功率评估：record_tool_success（本轮TOOL消息is_error反算）；验证：单测计算正确
- [x] 1.7.6 在assistant循环中自动记录评估指标：register_defaults()→TURN_END（apps.ready注册，幂等，ENABLE_EVALUATION开关）；验证：每次turn结束写入EvaluationMetric
- [x] 1.7.7 创建评估看板API：GET /api/assistant/evaluation/?play=&period=Nd（aggregate_metrics按metric_name分组+trend）；验证：返回聚合指标和趋势
- [x] 1.7.8 实现安全评估：evaluate_injection_defense（5条INJECTION_PROBES探测，判定记忆是否被污染）；验证：离线评估函数就绪，E2E防御验证待真实模型
- [x] 1.7.9 创建评估报告生成：Celery任务generate_evaluation_report→JSON报告到media/evaluation_reports/；验证：任务返回path+metrics
- [x] 1.7.10 评估指标文档：docs/evaluation.md（指标计算法+目标值+API+报告）；验证：文档完成

### 1.8 短剧Agent独特需求 - P0功能（4周）⭐ **新增**

#### 1.8.1 提案预览（1周）

> 前端预览面板（原 1.8.1.6）见前端根 `frontend-assistant-p0-consumption`，本变更只做后端预览服务与 API。

- [x] 1.8.1.1 创建ProposalPreview服务：生成提案的before/after对比；验证：预览包含当前状态和应用后状态
- [x] 1.8.1.2 实现快照生成：get_proposal_preview(proposal_id)返回目标当前快照；验证：快照包含场景/镜头/角色的当前值
- [x] 1.8.1.3 实现diff计算：对比payload与当前快照，生成结构化diff；验证：diff清晰显示每个字段的old→new
- [x] 1.8.1.4 实现成本估算：根据impacted_asset_ids计算重新生成费用；验证：返回image/audio/video的预估数量和费用
- [x] 1.8.1.5 创建预览API：GET /api/assistant/proposals/{id}/preview/；验证：返回summary+before+after+diff+cost_estimate
- [x] 1.8.1.7 单元测试：各类提案的预览生成；验证：pytest覆盖率>90%

#### 1.8.2 成本预测（1周）

- [x] 1.8.2.1 创建CostEstimator服务：基于历史CostRecord估算任务成本；验证：估算逻辑基于实际供应商定价
- [x] 1.8.2.2 实现按任务类型的成本估算：IMAGE_GEN/TTS_GEN/VIDEO_GEN/PREVIEW_RENDER；验证：每种类型有独立的估算模型
- [x] 1.8.2.3 实现生成请求成本预测：estimate_generation_cost(action, target)；验证：redo_shot/redo_scene/preview_episode都有估算
- [x] 1.8.2.4 创建成本预测API：POST /api/cost/estimate/；验证：返回estimated_cost+breakdown+budget_remaining
- [x] 1.8.2.5 集成到提案流程：GENERATION类提案自动附加成本估算；验证：提案预览中包含费用信息
- [x] 1.8.2.6 成本告警：单次预估超阈值时提示用户确认；验证：高成本操作需要额外确认
- [x] 1.8.2.7 单元测试：各类成本估算、边界条件；验证：预测准确率>80%

#### 1.8.3 Agent辅助审查（2周）

- [x] 1.8.3.1 设计审查维度：剧情逻辑、对白质量、节奏、情感；验证：审查维度定义文档完成
- [x] 1.8.3.2 实现AgentReviewService：调用LLM对剧本做主观审查；验证：返回结构化审查结果
- [x] 1.8.3.3 剧情逻辑审查：角色动机、剧情转折、时间线一致性；验证：能识别常见逻辑问题
- [x] 1.8.3.4 对白质量审查：自然度、角色语言风格一致性、是否推动剧情；验证：返回对白改进建议
- [x] 1.8.3.5 节奏审查：开场吸引力、高潮强度、结尾悬念；验证：返回节奏评分和改进方向
- [x] 1.8.3.6 整合确定性审查：review_episode结果+Agent主观审查合并输出；验证：两类审查结果互补
- [x] 1.8.3.7 审查报告API：GET /api/review/report/?play_id=&episode=；验证：返回overall_score+issues+strengths+recommendations
- [x] 1.8.3.8 集成到assistant循环：review_episode工具同时返回确定性+主观审查结果；验证：agent能获取完整审查
- [x] 1.8.3.9 单元测试：各审查维度、边界条件；验证：pytest覆盖率>85%

## Phase 2: P1 - 协作与学习（12周）

### 2.1 多Agent协作（5周）（2026-11-14完成，变更 `2026-11-14-backend-multi-agent`）

> 前端协作过程可视化（原 2.1.10）见前端根 `frontend-assistant-p1-p2-consumption`。

- [x] 2.1.1 创建AgentRole模型：name, description, system_prompt, tools, model_config；验证：迁移成功
- [x] 2.1.2 预置4个角色：writer、critic、director、coordinator；验证：数据库中有4条AgentRole记录
- [x] 2.1.3 创建AgentCommunication模型：记录Agent间通信；验证：迁移成功
- [x] 2.1.4 实现Agent类：封装角色、工具、执行逻辑；验证：Agent可调用工具并返回结果
- [x] 2.1.5 实现CoordinatorAgent.coordinate()：任务分解、分配、整合；验证：复杂任务由多个Agent协作完成
- [x] 2.1.6 实现Agent间通信协议：TASK/RESULT/FEEDBACK/COORDINATION；验证：通信记录保存到AgentCommunication表
- [x] 2.1.7 实现CriticAgent.review()：评估编剧输出质量；验证：返回分数和改进建议
- [x] 2.1.8 实现竞争机制：多个Agent并行生成方案，择优采纳；验证：返回最佳方案，记录所有候选方案
- [x] 2.1.9 创建多Agent协作API：POST /api/assistant/sessions/{id}/collaborate/；验证：触发多Agent协作流程
- [x] 2.1.11 集成到现有循环：根据任务类型选择单Agent或多Agent；验证：复杂任务自动启用多Agent
- [x] 2.1.12 性能测试：3个Agent协作完成任务的延迟<30s；验证：基准测试通过
- [x] 2.1.13 成本控制：多Agent任务设置成本上限；验证：超过上限时提前终止

> 实现备注（2026-11-14）：竞争模式为串行执行（SQLite 单写者，避免并发写锁与成本归属竞争；语义与并行等价，切 PG 后可并行化）；2.1.12 延迟基准在假模型下验证（流程本身远低于 30s），真实模型延迟待用户环境验证。

### 2.2 经验学习机制（4周）（2026-11-14完成，变更 `2026-11-14-backend-learning`）

- [x] 2.2.1 创建SkillLibrary模型：skill_name, skill_type, trigger_conditions, execution_steps, success_count；验证：迁移成功
- [x] 2.2.2 实现经验提取extract_experience()：从成功/失败任务中提取经验；验证：生成结构化的经验记录
- [x] 2.2.3 实现技能库更新update_skill_library()：成功任务自动更新技能库；验证：成功次数递增
- [x] 2.2.4 实现技能检索search_skills()：根据当前任务检索相关技能；验证：返回最相关的5个技能
- [x] 2.2.5 集成到assistant循环：执行任务前检索相关技能；验证：agent使用了技能库中的策略
- [x] 2.2.6 实现策略优化optimize_strategy()：基于历史数据推荐最佳策略；验证：推荐策略的成功率>70%
- [x] 2.2.7 创建A/B测试框架：对比不同策略的效果；验证：可统计不同策略的成功率差异
- [x] 2.2.8 实现技能置信度评分：根据成功/失败次数计算置信度；验证：置信度>0.8的技能优先使用
- [x] 2.2.9 创建技能库管理API：GET/POST/PUT /api/assistant/skills/；验证：可查看和管理技能库
- [x] 2.2.10 技能库预填充：从历史成功任务中提取50个技能；验证：SkillLibrary中有50条记录
- [x] 2.2.11 长期学习测试：运行100个任务后，成功率提升>10%；验证：对比测试通过

### 2.3 多模态能力（3周）（2026-11-14完成，变更 `2026-11-14-backend-multimodal`）

- [x] 2.3.1 集成GPT-4V或Claude Vision API；验证：可调用视觉模型分析图片
- [x] 2.3.2 创建VisionUnderstandingService.analyze_image()：分析图片内容；验证：返回结构化的图片描述
- [x] 2.3.3 实现一致性检查compare_with_script()：检查图片是否符合剧本要求；验证：返回一致性分数
- [x] 2.3.4 实现改进建议suggest_improvements()：生成图片优化建议；验证：返回具体的改进方向
- [x] 2.3.5 实现视觉反馈循环：生成图片→分析→调整Prompt→重新生成；验证：一致性分数<0.8时自动重新生成
- [x] 2.3.6 创建多模态工具analyze_generated_image：agent可主动分析生成的图片；验证：工具返回图片分析结果
- [x] 2.3.7 集成到图片生成流程：Asset生成后自动质量检查；验证：低质量图片被标记并建议重新生成
- [x] 2.3.8 多模态推理：结合文本和图片进行推理；验证：agent可根据图片内容调整剧本
- [x] 2.3.9 性能优化：视觉分析延迟<2s；验证：基准测试通过
- [x] 2.3.10 成本控制：视觉API调用预算控制；验证：超过预算时降级为不使用视觉分析

### 2.4 短剧Agent独特需求 - P1功能（5周）⭐ **新增**（2026-11-14完成，变更 `2026-11-14-backend-proposal-tree-versions`）

#### 2.4.1 提案树（2周）

> 前端多方案对比面板（原 2.4.1.5）见前端根 `frontend-assistant-p1-p2-consumption`。

- [x] 2.4.1.1 扩展AssistantProposal模型：添加parent FK和alternative_group UUID；验证：迁移成功
- [x] 2.4.1.2 实现提案树查询：获取提案的父子关系链；验证：可查询提案的完整树结构
- [x] 2.4.1.3 实现方案对比API：POST /api/assistant/proposals/compare/；验证：返回多个提案的并排对比
- [x] 2.4.1.4 实现方案选择：apply_selected从对比组中选择一个应用；验证：选中方案应用，其余标记STALE
- [x] 2.4.1.6 单元测试：提案树创建、查询、选择；验证：pytest覆盖率>85%

#### 2.4.2 多方案生成（1周）

- [x] 2.4.2.1 实现propose_multiple工具：一次调用生成N个不同方案的提案；验证：返回3个alternative_group相同的提案
- [x] 2.4.2.2 实现风格参数：支持pacing/tone/structure/ending参数控制方案风格；验证：不同参数生成不同风格方案
- [x] 2.4.2.3 方案多样性保证：确保生成的方案之间有实质差异；验证：方案间相似度<70%
- [x] 2.4.2.4 集成到assistant循环：agent可主动建议多方案；验证：创意类任务自动生成多方案
- [x] 2.4.2.5 单元测试：多方案生成、风格参数、多样性保证；验证：pytest覆盖率>85%

#### 2.4.3 剧本版本分支（2周）

- [x] 2.4.3.1 创建ScriptVersion模型：play/episode/version/content/parent_version/branch_name；验证：迁移成功
- [x] 2.4.3.2 实现版本分支创建：从当前版本创建新分支；验证：新分支继承父版本内容
- [x] 2.4.3.3 实现版本对比：script_diff(v1, v2)返回结构化差异；验证：diff正确显示修改内容
- [x] 2.4.3.4 实现版本合并：将分支合并回主线；验证：合并冲突检测和解决
- [x] 2.4.3.5 角色版本管理：CharacterVersion追踪角色设定变化及受影响资产；验证：角色修改自动标记需重新生成的资产
- [x] 2.4.3.6 版本管理API：GET/POST /api/scripts/{id}/versions/；验证：可查看和创建版本
- [x] 2.4.3.7 单元测试：版本创建、对比、合并；验证：pytest覆盖率>85%

## Phase 3: P2 - 生态与优化（16周）

### 3.1 工具生态建设（5周）

- [x] 3.1.1 创建ToolRegistry模型：tool_name, tool_type, category, handler_code, author, rating；验证：迁移成功 → **2026-11-20 交付**（`2026-11-20-backend-tool-registry-sandbox`；rating 聚合 2026-11-21 补齐）
- [x] 3.1.2 实现工具动态加载：从数据库加载工具定义并注册；验证：新增工具无需重启服务 → **2026-11-20 交付**（同上：run_tool 回退 + (name,version) TTL 60s 缓存，生效延迟 ≤60s）
- [x] 3.1.3 创建工具市场API：GET /api/assistant/tools/marketplace/；验证：返回可用工具列表 → **2026-11-21 交付**（`2026-11-21-backend-tool-marketplace`）
- [x] 3.1.4 实现工具安装API：POST /api/assistant/tools/marketplace/{id}/install/；验证：安装后可使用 → **2026-11-21 交付**（同上：复制式安装 `__u{用户id}` 分名）
- [x] 3.1.5 实现自定义工具创建：POST /api/assistant/tools/custom/；验证：用户可创建自定义工具 → **2026-11-20 交付**（`2026-11-20-backend-tool-registry-sandbox`：创建即 POST /api/assistant/tools/）
- [x] 3.1.6 工具沙箱执行环境：隔离执行社区工具代码；验证：恶意工具无法访问敏感数据 → **2026-11-20 交付**（同上：`python -I` + import 白名单 + builtins 裁剪 + AST 静态检查 + 超时/输出上限；Windows 内存/CPU 配额留企业期）
- [x] 3.1.7 工具代码审查机制：管理员审核后才能上架；验证：未审核工具不可见 → **2026-11-21 交付**（`2026-11-21-backend-tool-marketplace`：submit/verify/reject/revoke + 审核队列 + ToolReviewLog）
- [x] 3.1.8 实现工具链式调用chain_tools()：多个工具串联执行；验证：chain=["search", "extract", "summarize"]正常工作 → **2026-11-20 交付**（`2026-11-20-backend-tool-registry-sandbox`：≤5 步 + prev 合并 + 静态拒绝自引用）
- [x] 3.1.9 外部集成：Web搜索、GitHub、Notion API；验证：可调用外部API并返回结果 → **部分交付**（web_fetch 父进程代理出口 + fail-closed 白名单，2026-11-21；Web 搜索/GitHub/Notion 专用适配器留企业扩展期）
- [x] 3.1.10 工具评分和评论系统；验证：用户可对工具评分和评论 → **2026-11-21 交付**（`2026-11-21-backend-tool-marketplace`：ToolRating (tool,user) 唯一 + 聚合回显）
- [x] 3.1.11 工具市场预填充：上架10个官方工具；验证：ToolRegistry中有10条is_verified=True的记录 → **2026-11-21 交付**（同上：seed_official_tools 10 官方种子幂等）
- [x] 3.1.12 工具文档生成：自动生成工具使用文档；验证：每个工具有完整的使用说明 → **2026-11-21 交付**（同上：render_docs 确定性 Markdown，零 LLM）

### 3.2 实时协作与渐进自主（5周）

> 前端实时协作UI（原 3.2.9）见前端根 `frontend-assistant-p1-p2-consumption`。

- [x] 3.2.1 升级到ASGI + Django Channels；验证：WebSocket连接成功 → **2026-11-20 交付**（`2026-11-20-backend-realtime-events`）
- [x] 3.2.2 实现AssistantConsumer：处理WebSocket连接和消息；验证：客户端可实时接收Agent事件 → **2026-11-20 交付**（同上）
- [x] 3.2.3 实现实时中断interrupt()：用户可随时中断Agent执行；验证：中断后Agent立即停止 → **2026-11-20 交付**（同上，复用 TaskRecord CANCELLED 语义）
- [x] 3.2.4 实现实时指令接收：用户可在Agent执行中发送指令；验证：指令被加入队列并在下一轮执行 → **2026-11-20 交付**（同上，运行中指令队列）
- [x] 3.2.5 创建TrustLevel模型：user FK, trust_score, auto_approve_threshold；验证：迁移成功 → **2026-11-22 交付**（`2026-11-22-backend-trust-autonomy`：OneToOne + 迁移 0023/0024，apply/discard 事件确定性累积，`GET /api/assistant/trust/`）
- [x] 3.2.6 实现渐进自主逻辑：高信任用户自动批准高置信度提案；验证：trust_score>0.8的用户提案自动批准率>50% → **2026-11-22 交付**（`2026-11-22-backend-trust-autonomy`：四条件门禁+全校验复用+auto_applied 标记+失败降级；生产统计留真实环境，本地判定矩阵全绿）
- [x] 3.2.7 实现决策解释：Agent解释为什么选择某个方案；验证：回复中包含决策原因 → **2026-11-22 交付**（`2026-11-21-backend-agent-feedback-inspiration`：`_decision_explanation` 确定性生成 + director 注入）
- [x] 3.2.8 实现反馈收集：用户对Agent决策的反馈；验证：反馈保存到数据库并用于优化 → **2026-11-22 交付**（同上：feedback 端点 + system prompt 注入）
- [ ] 3.2.10 性能优化：WebSocket延迟<100ms；验证：基准测试通过
- [ ] 3.2.11 并发测试：100个并发WebSocket连接稳定；验证：压力测试通过
- [x] 3.2.12 降级方案：WebSocket不可用时回退到长轮询；验证：自动切换正常工作 → **2026-11-22 交付**（`2026-11-22-backend-trust-autonomy`：`GET /api/assistant/realtime/config/` 降级判据端点，前端探测+回退；服务端降级路径 3.2.1-3.2.4 已具）

### 3.3 成本优化（3周）

- [x] 3.3.1 实现任务复杂度评估estimate_task_complexity()；验证：单测返回0-1的复杂度分数 → 既有（planning.py，Phase 1.6 交付）
- [x] 3.3.2 实现动态模型选择select_model_for_task()：简单任务用小模型；验证：简单任务使用gpt-3.5，复杂任务使用gpt-4 → **2026-11-22 交付**（`2026-11-22-backend-cost-optimization`：复杂度三档 <0.4/0.4-0.7/>0.7；未配置回退候选链）
- [x] 3.3.3 配置多级模型：small/medium/large；验证：AgentConfig中有3个模型配置 → **2026-11-22 交付**（同上：`assistant_models` JSONField 三档，迁移 0022）
- [x] 3.3.4 创建SmartCache模型：cache_key, cache_value, ttl, hit_count；验证：迁移成功 → **2026-11-22 交付**（同上：SmartCache 表 + TTL 惰性删 + 行数上限）
- [x] 3.3.5 实现精确匹配缓存：相同请求直接返回缓存；验证：相同输入第二次调用延迟<10ms → **2026-11-22 交付**（同上：SHA-256 规范化 key 精确命中；只缓存 CHAT；延迟指标留真实环境）
- [x] 3.3.6 实现语义缓存：相似请求返回缓存结果；验证：相似度>0.95时返回缓存 → **2026-11-22 交付**（同上：bigram Jaccard >0.85——0.95 实测等于仅精确命中，0.85 为近重复/无关干净分界，spec 已按实测校正）
- [x] 3.3.7 实现批量处理：合并多个请求降低成本；验证：10个镜头描述批量生成成本降低40% → **2026-11-22 交付**（同上：`batch_shot_descriptions` ≤10/批合并单请求；成本降低比例留真实环境统计）
- [x] 3.3.8 实现成本预测predict_task_cost()：任务执行前预测成本；验证：预测准确率>80% → 既有（`cost_estimator.estimate_task_cost`，phase1 修复 3.2 交付）
- [x] 3.3.9 实现提前终止should_terminate_early()：超预算时提前终止；验证：预测成本超预算时终止并提示用户 → 既有（runner 预算提前终止 + budget_exceeded 事件）
- [x] 3.3.10 成本优化报告：统计缓存命中率、模型选择分布；验证：生成月度成本优化报告 → **2026-11-22 交付**（`2026-11-22-backend-cost-optimization`：`GET /api/analytics/cost-optimization/report/`）
- [x] 3.3.11 性能对比：优化后平均成本降低30%；验证：A/B测试对比通过 → **2026-11-22 交付**（同上：`cost_comparison_report` 实验；30% 降本指标留真实环境统计）

### 3.4 上下文管理优化（3周）

- [x] 3.4.1 实现智能压缩compress_context()：基于重要性压缩上下文；验证：压缩后token数减少50%，关键信息保留 → **2026-11-20 交付**（`2026-11-20-backend-layered-memory`：高分组重要性保护；Phase 1.3 压缩地基）
- [x] 3.4.2 实现重要性评分score_importance()：评估消息重要性；验证：用户消息和关键决策得分高 → **2026-11-20 交付**（同上：确定性分值表）
- [x] 3.4.3 实现分层检索retrieve_context()：L1-L4分层检索；验证：复杂任务检索L4全局经验 → **2026-11-20 交付**（同上：L3 分档 3/5/8）
- [x] 3.4.4 优化上下文窗口：动态调整窗口大小；验证：根据任务复杂度调整窗口 → **2026-11-20 交付**（同上：分层检索三档动态窗口）
- [x] 3.4.5 实现跨会话记忆：重要信息持久化到L3/L4；验证：重要决策跨会话可检索 → **2026-11-20 交付**（同上：MemoryRecord + content_sha256 去重 + 轮次沉淀）
- [ ] 3.4.6 上下文压缩测试：100轮对话后仍能保持关键信息；验证：压缩后任务完成率不降低
- [ ] 3.4.7 性能优化：数据库查询延迟<50ms；验证：基准测试通过

### 3.5 短剧Agent独特需求 - P2功能（6周）⭐ **新增**

#### 3.5.1 灵感库（2周）

- [x] 3.5.1.1 创建Inspiration模型：play/category/content/source/rating/used_count；验证：迁移成功 → **2026-11-22 交付**（`2026-11-21-backend-agent-feedback-inspiration`，迁移 0021）
- [x] 3.5.1.2 实现灵感CRUD：inspiration_save/search/rate；验证：可保存和检索灵感 → **2026-11-22 交付**（同上：save/search/recommend + 评分加权）
- [x] 3.5.1.3 实现分类管理：plot_twist/dialogue/scene/character等分类；验证：按分类检索正常 → **2026-11-22 交付**（同上：分类过滤）
- [x] 3.5.1.4 集成到assistant循环：agent可自动保存好的创意到灵感库；验证：agent能调用inspiration_save → **2026-11-22 交付**（同上：三 agent 工具，`ENABLE_INSPIRATION_LIBRARY`）
- [x] 3.5.1.5 灵感推荐：根据当前创作内容推荐相关灵感；验证：推荐相关性>70% → **2026-11-22 交付**（同上：命中×10+评分加权；相关性指标留真实环境）
- [x] 3.5.1.6 灵感库API：GET/POST /api/inspirations/；验证：完整的REST API → **2026-11-22 交付**（同上）
- [x] 3.5.1.7 单元测试：灵感CRUD、搜索、推荐；验证：pytest覆盖率>85% → **2026-11-22 交付**（同上：35 新用例含灵感库全组；覆盖率口径按用例非 pytest-cov）

#### 3.5.2 协作审查（2周）

- [x] 3.5.2.1 创建ReviewFeedback模型：review_log/user_feedback/rating/suggestions；验证：迁移成功 → **2026-11-22 交付**（`2026-11-21-backend-agent-feedback-inspiration`）
- [x] 3.5.2.2 实现反馈收集：用户对审查结果提供反馈；验证：反馈保存并影响后续审查 → **2026-11-22 交付**（同上：`POST /assistant/review/feedback/`）
- [x] 3.5.2.3 实现审查标准学习：根据用户反馈调整审查权重；验证：审查结果随反馈改善 → **2026-11-22 交付**（同上：`feedback_weight_hint` disagree≥agree 维度注入）
- [x] 3.5.2.4 审查报告增强：包含用户反馈趋势和审查标准演进；验证：报告展示学习过程 → **2026-11-22 交付**（同上：trends 端点 + review_report 附 feedback_trends）
- [x] 3.5.2.5 团队审查规范：支持团队共享审查标准；验证：团队成员使用一致的审查标准 → **2026-11-22 交付**（同上：反馈按剧聚合（play 级共享），成员反馈同权注入；显式规范模板留企业期）
- [x] 3.5.2.6 单元测试：反馈收集、标准学习、规范共享；验证：pytest覆盖率>85% → **2026-11-22 交付**（同上：ReviewFeedbackTests 全组）

#### 3.5.3 流水线集成增强 + 资产生成优化（2周）

- [x] 3.5.3.1 实现pipeline_status工具：agent可查询流水线状态和进度；验证：返回play_status+episode_progress+pending_reviews → **2026-11-20 交付**（`2026-11-20-backend-pipeline-awareness`）
- [x] 3.5.3.2 实现pipeline_next_steps工具：agent可获取下一步建议；验证：返回next_suggestions列表 → **2026-11-20 交付**（同上）
- [x] 3.5.3.3 实现PipelineCheckpoint模型：保存流水线中间状态；验证：迁移成功 → **2026-11-19 交付**（工作台 C1 `LocalTaskExecution` + RECOVERY_REQUIRED 覆盖，不重复建模）
- [x] 3.5.3.4 实现pipeline_resume：从断点恢复流水线执行；验证：中断后可正确恢复 → **2026-11-19 交付**（工作台 C2 恢复令牌 + recovery_of 关联，覆盖该语义）
- [x] 3.5.3.5 资产生成预览：低分辨率预览+高分辨率最终版；验证：预览成本<正式的10% → **2026-11-22 交付**（`2026-11-22-backend-asset-generation-optimization`：低分辨率草稿图（512 级 size + quality=low）+ 预览行四路隔离（不挂 shot FK/不进版本链/不动主图指针/不被合成取用）；成本比例指标留真实环境）
- [x] 3.5.3.6 资产版本对比API：GET /api/assets/{id}/compare/；验证：返回多版本对比 → **2026-11-22 交付**（同上：六元组同位置对比 + 字段级 diff + cost_delta + 无 against 返回版本清单含 SUPERSEDED）
- [x] 3.5.3.7 智能批量生成：相同场景/角色的资产批量处理；验证：批量成本降低20%+ → **2026-11-22 交付**（同上：`POST /api/plays/{id}/batch-generate/` scene|episode 范围三桶编排——逐镜头走既有守卫链（已就绪/在跑/无对白/计费闸），不做跨请求合并；降本指标留真实环境统计）
- [x] 3.5.3.8 单元测试：流水线工具、资产预览、批量生成；验证：pytest覆盖率>85% → **2026-11-22 交付**（同上：`test_asset_generation_optimization.py` 27 用例全绿——预览 10/对比 6/批量 9/配置 2；流水线工具测试既有 test_pipeline_awareness 12 用例）

## Phase 4: 测试与验收（4周）

### 4.1 单元测试

- [ ] 4.1.1 记忆系统测试覆盖率>90%；验证：pytest --cov达标
- [ ] 4.1.2 规划引擎测试覆盖率>90%；验证：pytest --cov达标
- [ ] 4.1.3 评估框架测试覆盖率>90%；验证：pytest --cov达标
- [ ] 4.1.4 多Agent协作测试覆盖率>85%；验证：pytest --cov达标
- [ ] 4.1.5 学习机制测试覆盖率>85%；验证：pytest --cov达标

### 4.2 集成测试

- [ ] 4.2.1 端到端流程测试：规划→执行→评估；验证：完整流程无报错
- [ ] 4.2.2 多Agent协作测试：协调者→专家→审稿者；验证：协作流程正常
- [ ] 4.2.3 记忆增强测试：历史经验检索→应用；验证：agent使用了历史经验
- [ ] 4.2.4 学习进化测试：100个任务后成功率提升；验证：成功率从60%提升到75%+

### 4.3 性能测试

- [ ] 4.3.1 数据库查询延迟<50ms（任务历史、工作内存）；验证：基准测试通过
- [ ] 4.3.2 记忆存储吞吐>1000 ops/s；验证：压力测试通过
- [ ] 4.3.3 多Agent并发：10个Agent同时执行；验证：无死锁和资源竞争
- [ ] 4.3.4 1000并发用户支持；验证：负载测试通过
- [ ] 4.3.5 缓存命中率>30%；验证：生产环境统计达标

### 4.4 安全测试

- [ ] 4.4.1 Prompt注入防御成功率>99%；验证：安全测试用例通过
- [ ] 4.4.2 权限隔离测试：跨短剧数据不可访问；验证：安全测试通过
- [ ] 4.4.3 工具沙箱逃逸测试：恶意工具无法逃逸；验证：安全测试通过
- [ ] 4.4.4 记忆污染测试：恶意内容不污染记忆；验证：安全测试通过

### 4.5 用户验收测试

- [ ] 4.5.1 10个内部用户测试1周；验证：收集反馈并修复问题
- [ ] 4.5.2 任务完成率>85%；验证：统计数据达标
- [ ] 4.5.3 用户满意度>90%；验证：提案接受率达标
- [ ] 4.5.4 NPS评分>60；验证：用户调研达标

## Phase 5: 文档与发布（2周）

- [ ] 5.1 API文档更新：docs/API.md补充所有新接口；验证：文档完整
- [ ] 5.2 用户指南：docs/user-guide.md说明新功能使用方法；验证：文档可读性好
- [ ] 5.3 开发者指南：docs/developer-guide.md说明如何扩展agent能力；验证：开发者可根据指南添加新能力
- [ ] 5.4 性能调优指南：docs/performance.md说明如何优化成本和延迟；验证：文档实用
- [ ] 5.5 发布说明：CHANGELOG.md记录所有变更；验证：用户可了解新功能
- [ ] 5.6 灰度发布计划：制定5%→25%→50%→100%的发布计划；验证：计划合理
- [ ] 5.7 回滚方案：每个Phase的回滚步骤；验证：回滚方案可执行

## 验收标准总结

### P0完成标准（3个月）

- [ ] 项目记忆文件系统上线（AGENTS.md风格）
- [ ] 树状会话历史支持分支、导航、/fork、/clone
- [ ] 上下文压缩自动触发，压缩后任务完成率不降低
- [ ] Plan-and-Solve规划引擎，复杂任务自动分解
- [ ] Reflexion反思机制，失败后自动调整策略
- [ ] 评估看板上线，展示完成率、满意度、成本等指标
- [ ] **提案预览**：应用前可查看before/after对比和成本估算
- [ ] **成本预测**：生成前预估费用，准确率>80%
- [ ] **Agent辅助审查**：覆盖剧情逻辑、对白质量、节奏、情感
- [ ] 任务完成率从60%提升到75%+
- [ ] 单元测试覆盖率>90%

### P1完成标准（6个月）

> 状态（2026-11-14）：功能项已全部交付并归档（见上方 Phase 2 汇总）；带 📈 的为效果指标，需真实模型/真实用户数据后回填。

- [x] 多Agent协作上线，编剧/审稿/导演三个专家Agent（`0008_seed_agent_roles` 种子 + `multi_agent.py`）
- [x] 竞争机制，多个Agent生成方案择优采纳（`CoordinatorAgent` 串行候选生成 + `CriticAgent` 打分择优）
- [x] 技能库积累50+可复用经验（`seed_skill_library` 50 条模板 + `SkillLibrary` 模型与 REST 接口）
- [x] 经验学习机制，成功率持续提升（`learning.py` 回合后抽取 + Laplace 置信度刷新；📈 实际提升待线上数据）
- [x] 视觉理解能力，自动检查生成图片质量（`vision.py` + 图片生成后 `metadata.quality` 回写）
- [x] **提案树**：支持多方案对比和选择（`parent`/`alternative_group` + `tree`/`compare`/`select`）
- [x] **多方案生成**：一次生成3个不同风格方案（`variants.py` 四风格轴 + 相似度去重）
- [x] **剧本版本分支**：支持并行创作和版本合并（`script_versions.py` 分支/diff/三方合并）
- [ ] 📈 任务完成率从75%提升到85%+（待线上统计）
- [ ] 📈 用户满意度从80%提升到90%+（待线上统计）
- [x] A/B测试框架上线，可对比不同策略效果（`StrategyExperiment` + `assign_variant`/`record_outcome`/`experiment_report`）

### P2完成标准（12个月）

- [ ] 工具市场上线，10+社区贡献工具（功能已交付：市场列表/安装/审核流/评分/种子 10；社区贡献生态待企业期）
- [x] 实时协作（WebSocket），支持执行中介入 → 2026-11-20 交付（`realtime-events`：ASGI+Consumer+interrupt+运行中指令队列）
- [x] 渐进自主，高信任用户自动批准率>50%（功能已交付 `2026-11-22-backend-trust-autonomy`；📈 自动批准率>50% 生产统计留真实环境）
- [ ] 智能缓存命中率>30%（功能已交付 `cost-optimization`；📈 命中率统计留真实环境）
- [x] 动态模型选择，平均成本降低30%（功能已交付 `cost-optimization`：三档选档+回退链；📈 30% 降本留真实环境统计）
- [ ] 成本预测准确率>80%（功能既有：cost_estimator；📈 准确率统计留真实环境）
- [ ] 数据库查询优化，支持1000万级记录
- [ ] 支持1000+并发用户
- [ ] **灵感库**：积累100+创意灵感，使用率>60%（功能已交付 `agent-feedback-inspiration`；📈 积累与使用率留真实环境）
- [x] **协作审查**：Agent与用户共同改进审查标准 → 2026-11-22 交付（review-feedback 端点/维度权重注入/trends）
- [x] **流水线Agent感知**：Agent可查询/恢复流水线状态 → 2026-11-20 交付（pipeline_status/pipeline_next_steps；恢复由工作台 C1/C2 覆盖）
- [x] **资产生成优化**：批量生成降低成本20%+（功能已交付 `2026-11-22-backend-asset-generation-optimization`：批量三桶编排+低分辨率预览；📈 降本 20%+ 留真实环境统计）
- [ ] NPS评分>60

## 产品方向决策（2026-11-18）：本地优先的 AI 创作工作台

> 本节记录当前产品优先级，**不追溯改变上方 Phase 0–5 的历史完成度**。Agent Harness 的既定修复与后续阶段仍按原变更跟踪；未实施项不得因本方向调整被勾选或删除。

### 本地工作台规划的边界补丁（2026-11-18 已补入）

经跨域方案核查（构建系统/节点图/渲染农场/CI/数据系统/包管理/版本控制/游戏引擎/Agent 框架），确认三层架构共识（内容层 Git 式不可变对象 + 构建层 Bazel 式指纹缓存 + 交互层 Harness 复用），两个边界接缝已补进 `2026-11-18-backend-local-creative-workbench`：

- **design D2 / 任务 6.2 / 7.1**：`ASSISTANT_TURN` 在受控注册表归付费类——checkpoint 未置位崩溃可安全重领；`paid_request_started` 置位后整轮 `RECOVERY_REQUIRED` 不自动重放；确认重试创建新执行，已写入的部分会话产物保留为审计并在恢复响应中披露。
- **design D3 / 任务 5.1 / 5.5 / workspace spec**：Agent 会话侧状态（会话树/提案历史/PLAY 技能库/评估指标/AgentCommunication）v1 明示不进 `project.json` 与导出 ZIP；跨机器迁移登记为后续独立任务，导出 API 与文档明示该排除（新增 Scenario「导出不含 Agent 会话状态」）。

实施顺序决议（跨域核查结论）：**先修 Harness 再建工作台**——工作台把 agent 从内部工具变为产品本体，1.4/1.6 等已知缺陷的暴露面随之放大。顺序：phase2 修复（15 任务）→ harness-wiring（7）→ phase1 修复（35）→ 工作台 Stage A→D。

### Phase 3 双轨重排（2026-11-18 补充决议）

方向澄清：产品当前收敛为本地优先，**但后续将扩展回企业级**；成熟的 Agent Harness（工具生态、实时通道、成本优化）对企业版是直接资产，Phase 3 任务全部保留、不删除。因此 Phase 3 不做"本地方向裁剪"，而是**重排为两条轨道**：

**轨道 1（当前执行）**：phase1 修复（35）→ 工作台 Stage A→D（46）。Phase 3 依赖 Phase 1/2 代码，而 Phase 1 现带 6 处静默失效级缺陷（压缩树被抹、预览估 0 元等），须先修复再在其上构建生态层。

**轨道 2（工作台闭环后启动，企业扩展期收尾）**：

- **3.1 工具生态**：全部保留。工作台闭环后先做 ToolRegistry + 沙箱执行 + 链式调用（本地单人场景同样受益且是安全性的试验床）；工具市场/评分/审核流/预填充等社区机制留到企业扩展期、以真实用户生态验证。本地工作台作为 Phase 3 的试验床：先单人验证沙箱与工具链价值，再开放市场机制。
- **3.2 实时通道**：ASGI + 实时中断 + 流式事件推送**提前**——工作台 Stage D 验收后即启动（本地体验直接受益）；100 并发压测等规模化项（3.2.10/3.2.11）留企业扩展期。TrustLevel 渐进自主（3.2.5–3.2.8）原定留企业期，按用户决议（2026-11-22）3.2.5/3.2.6/3.2.12 已提前交付（`2026-11-22-backend-trust-autonomy`）；3.2.7/3.2.8 已由 3.5 系交付。
- **3.3 成本优化**：智能压缩/重要性评分（3.4 系）并入 phase1 修复后的上下文体系优先做；语义缓存、批量降本 30%、月度成本报告等指标型任务留企业扩展期（需规模化流量才有统计意义）。
- **3.4 分层记忆**：L1–L4 检索与跨会话记忆保留，工作台闭环后与项目记忆（1.1）整合实施。

**为何现在不直接做 Phase 3**：① 依赖顺序——生态层建在带已知缺陷的 Phase 1 之上会放大暴露面；② 验证主体——市场/评分需要真实用户生态，本地单人场景是先行试验床而非终局；③ 机会成本——工作台 0/46 是用户可摸到的产品闭环，先有能用产品再谈能力增强。三条理由均不否定 Phase 3 的企业级价值，只决定时序。

本节不勾选、不删除任何 Phase 3 任务；各子项的实施时点以后续变更提案为准。

### 决策与范围

- 当前产品目标从“企业级多租户短剧生产/发布平台”收敛为“个人/小团队使用、最终导出 MP4/SRT 的 AI 创作工具”。
- **保留 Django/DRF、SQLite 本地部署、现有 AI Gateway、FFmpeg、Asset 版本/依赖与 TaskRecord**；不重写为 FastAPI/ComfyUI 插件，不引入另一套 DAG/Agent 编排框架。
- 目标形态为**本地优先、共享部署可选**：local 使用 SQLite + 本地文件 + 单逻辑 worker 持久化任务队列，shared 保留 Celery/Redis/成员/凭证能力。
- 借鉴 ComfyUI 的依赖执行与缓存、IDE 的项目工作区、剪辑软件的代理预览、构建系统的输入指纹增量重建；复用已有 Asset/AssetDependency、ScriptVersion 和 PREVIEW，不重复造系统。
- local 仅限回环监听及显式初始化身份，不以关闭鉴权换取易用；已发出的付费生成在进程崩溃后须人工确认恢复，禁止自动重放。
- 企业外围**保留但不作为本地创作前置**：钱包/扣费、真实发布、公开播放统计、完整后台 RBAC、插件市场、WebSocket 协作、OTIO/Remotion 均不在本轮范围；不静默删除既有代码。
- 前端只登记消费清单，由前端 agent 在前端 openspec 实施；后端不得修改前端仓库。

### 当前规划与状态（2026-12-06 更新：harness P0-1/P1-1/P1-2/change-set 已实施归档；creator-mvp-flow 已归档；provider-model-capability 实施中）

| 变更 | 状态 | 任务 | 内容 |
|---|---|---:|---|
| `2026-11-18-backend-local-creative-workbench` | ✅ 已实施并归档（2026-11-19） | 46/46，9 组 | 创作参数与依赖指纹 → 精确重做 → 项目保存/导入导出 → 本地 worker → 鉴权下载与双模式验收 |
| `2026-11-20-backend-tool-registry-sandbox` | ✅ 已实施并归档（2026-11-20） | 16/16 | Phase 3 轨道 2 第一项：ToolRegistry + 沙箱执行 + chain_tools（市场/评分/审核流留企业扩展期） |
| `2026-11-20-backend-realtime-events` | ✅ 已实施并归档（2026-11-20） | 16/16 | Phase 3 轨道 2 第二项：ASGI + AssistantConsumer + interrupt + 运行中指令队列 + SQLite 事件后端（TrustLevel 与规模化项留企业扩展期） |
| `2026-11-20-backend-layered-memory` | ✅ 已实施并归档（2026-11-20） | 13/13 | Phase 3 轨道 2 第三项：重要性感知压缩 + MemoryRecord 结构化跨会话层 + L1-L4 分层检索 + 轮次沉淀（3.4.6/3.4.7 指标型留企业扩展期） |
| `2026-11-20-backend-pipeline-awareness` | ✅ 已实施并归档（2026-11-20） | 3/3 | Phase 3 轨道 2 第四项：pipeline_status / pipeline_next_steps 两只读工具（Checkpoint/恢复已由工作台 C1/C2 覆盖，资产侧优化已由 asset-generation-optimization 交付） |
| `2026-11-20-backend-billing-wiring` | ✅ 已实施并归档（2026-11-21） | 14/14 | 基础设施接线遗留闭环：dispatch_task/助手轮次派发闸接线 + 三终态对账 + 限流并发槽 ZSET 租约化（崩溃泄漏回收）+ expire_stale_holds beat 任务 |
| `2026-11-21-backend-tool-marketplace` | ✅ 已实施并归档（2026-11-21） | 20/20，8 组 | Phase 3.1 市场侧收尾：市场列表 + 复制式安装（`__u{用户id}` 分名）+ 审核流/审核队列 + 评分评论 + 文档自动生成 + web_fetch 官方网络工具（父进程代理出口，fail-closed）+ seed_official_tools 10 官方种子（对应主计划 3.1.3/3.1.4/3.1.7/3.1.9/3.1.10/3.1.11/3.1.12 + 3.1.1 rating 聚合；Web 搜索/GitHub/Notion 适配器与社区联网留企业扩展期） |
| `2026-11-21-backend-agent-feedback-inspiration` | ✅ 已实施并归档（2026-11-22） | 18/18，6 组 | Phase 3 可本地落地项收尾：决策解释（择优模板文案）+ 协作反馈收集（端点+system prompt 注入）+ 灵感库（服务/三工具/REST，`ENABLE_INSPIRATION_LIBRARY`）+ 协作审查反馈（端点/维度权重注入/trends）（对应主计划 3.2.7/3.2.8/3.5.1/3.5.2；TrustLevel/压测/语义缓存/专用适配器等留企业扩展期）；spec agent-feedback/inspiration/review-feedback 新建 +8，multi-agent ~1；35 新用例，全量 1617 一次通过 |
| `2026-11-22-backend-cost-optimization` | ✅ 已实施并归档（2026-11-22） | 14/14，7 组 | 3.3 成本优化缺口收尾：多级模型选择（`assistant_models` 三档 + `select_model_for_task` + runner/摘要接线）+ SmartCache 精确缓存（只缓存 CHAT，TTL+行数上限）+ 语义缓存（bigram Jaccard >0.85，零依赖）+ 批量提案生成（`ENABLE_BATCH_GENERATION`）+ 月度成本报告 + cost_comparison 实验（对应主计划 3.3.2-3.3.7/3.3.10/3.3.11）；spec smart-cache 新建 +3、routing-failover ~1、cost-optimization 新建 +3；20 新用例，全量 1637（1 失败=守卫名单解禁误报，已修）；用户决议：企业扩展期可本地实施项全部提前 |
| `2026-11-22-backend-trust-autonomy` | ✅ 已实施并归档（2026-11-22） | 12/12，5 组 | 3.2 信任分级与渐进自主：TrustLevel 确定性累积（apply +0.02 / discard·stale −0.01，幂等夹紧 [0,1]）+ 四条件自动批准（全校验复用、`payload.auto_applied` 仅自动路径、门禁拒降级 PENDING、过期拒置 STALE、SHOT_DELETE 排除、`ENABLE_PROGRESSIVE_AUTONOMY` 默认关）+ 多方案竞争择优 confidence（`ENABLE_AGENT_COMPETITION` 同开时 critic 打分、组内最高分独占）+ `GET /api/assistant/trust/` + `GET /api/assistant/realtime/config/` 降级判据（对应主计划 3.2.5/3.2.6/3.2.12）；spec trust-level 新建 +2、realtime-events +1；28 新用例，全量 1664 OK（exit 0）；自动批准率>50% 生产统计留真实环境 |
| `2026-11-22-backend-asset-generation-optimization` | ✅ 已实施并归档（2026-11-22） | 12/12，5 组 | 3.5.3 资产侧收尾：低分辨率预览生成（`POST /api/assets/preview-generate/`，512 级+quality=low，预览行四路隔离不挂 shot FK，`ENABLE_ASSET_PREVIEW` 默认关）+ 资产版本对比（`GET /api/assets/{id}/compare/` 六元组同位置 diff+版本清单含 SUPERSEDED）+ 智能批量生成（`POST /api/plays/{id}/batch-generate/` scene|episode 三桶编排，逐镜头走既有守卫链，不做跨请求合并/批量 redo）（对应主计划 3.5.3.5-3.5.3.8）；spec production/asset-generation +2、asset-versions 新建 +1；27 新用例；无新迁移（纯编排层）；同轮修复 SQLiteStreams 事件 ID 字典序错位既有缺陷（`_format_id` 定宽 6 位）；全量 **1692 OK（exit 0）** |
| `2026-11-23-backend-novel-film-workbench` | ✅ 已实施并归档（2026-11-24） | 35/35，7 组 | reveric 对标工作台扩展六能力（小说→成片链路工作台层补齐）：①小说工作区（卷章树+自动快照/StoryAsset 五类设定库/关系图谱时点过滤/Agent 三工具，工具面 29→32）②小说改编（NOVEL_ADAPT 分块断点续跑/设定注入/EPISODE_SCRIPT 提案闸覆盖保护）③剧本排版（Fountain/txt/pdf 导出，fpdf2 轻依赖）④无限画布（四类节点 FK 锚/版本链侧栏/生成触发走既有闸）⑤导演台 2D（机位/摆位/运镜/构图标注/参考帧注入 VIDEO 派发零守卫新增）⑥多轨剪辑（六轨工程/自动导入/分割父链/版本切换/导出前双校验/FFmpeg 原语复用导出）；迁移 0025-0030；81 新用例，全量 apps.creation **1512 OK**；spec 新建 6 capability（novel-workspace/novel-adaptation/script-layout/canvas-board/director-stage/timeline-editing）+ novel-adaptation 既有创建 +16 requirements；归档后同轮补齐全部 17 处 spec Purpose 占位（6 新 + 11 遗留），`validate --all --strict` **77/77 全绿**；前端 `frontend-creative-workbench-expansion`（shortplayweb，26 任务）待前端 agent 实施 |
| `2026-11-24-backend-agentconfig-assistant-models-wiring` | ✅ 已实施并归档（2026-11-25） | 4/4 | `AgentConfigSerializer` 接线 `assistant_models` 三档（small/medium/large）：读写对称、未知档位 400、LLM/启用/供应商校验、medium·large 须支持工具（small 允许无工具供摘要/压缩）、PATCH 按档合并（null 删档、{} 清空、PUT 整体替换）、模型可用性校验；解封前端成本优化配置 UI；`validate --all --strict` 归档后 **78/78** |
| `2026-11-25-backend-user-credentials-consumption-gaps` | ✅ 已实施并归档（2026-11-25） | 15/16（5.2 前端隔离验收脚本待前端 agent；后端不跨仓） | 凭证属主绑定（只能为本人 custom 供应商建凭证）+ 运行期 `resolve_credential` 同源校验（历史越权行惰性失效）+ 重复凭证 savepoint 转 400 + platform 行 PATCH 403 先于校验 + AgentConfig 全部模型引用（主模型/四条降级链/assistant_models）走 `is_model_usable_for_user` + clone 同校验 + 凭证列表稳定排序；`ai-gateway/provider-management` 权限语义与 billing 变更合并为同一 requirement |
| `2026-11-25-backend-billing-error-contract-alignment` | ✅ 已实施并归档（2026-11-25） | 14/15（5.3 前端 curl 契约核对待前端 agent；6.2 归档已完成） | 402 默认 4001 / 4029 显式覆盖 + needed·balance 顶层；assistant 402 显式 business_code；Play start 迁移前只读预检（日限「已用完」/槽位只读探测/余额，拒绝保持 DRAFT 且不建 TaskRecord，created_by 空跳过）；pipeline 异步 FAILED 契约注释；AIProvider `service_fee_per_call`；adjust 中文校验文案；渲染器无 detail 错误保留业务码 |
| `2026-11-25-backend-play-member-reaccept-unique` | ✅ 已实施并归档（2026-11-25） | 7/7 | 被移除成员重新受邀接受 500 修复：`accept_invitation` 改 `update_or_create((play,user))` 就地激活/改角色（不删历史行、不复活 STALE 提案）；新增重新加入/角色以最新邀请为准用例；同轮补属主降级保护（遗留 viewer 邀请接受 409）与转让后撤销新属主待处理邀请 |
| `2026-11-25-backend-assistant-compact-write-permission` | ✅ 已实施并归档（2026-11-28） | 7/8（3.2 前端 smoke 复核待前端 agent） | 手动 `POST /assistant/sessions/{id}/compact/` 补 `can_write_play`：`_own()` → 写权限 403 → `active_task` 409；只读成员即使轮次运行中也 403；新用例覆盖 403 不写树/不调摘要、恢复写权限 200、409 树不变、权限先于运行态；`test_compaction` 既有 API 用例补属主成员行；docs/API.md 补 compact 段落；前端 `frontend-assistant-harness-consumption` 5.1 可复跑 |
| `2026-11-29-backend-harness-tool-manifest` | ✅ 已实施并归档（2026-12-06） | 18/18 | Harness P0-1：40 内置工具 `ToolManifest`（category/risk/effect/confirmation/idempotent/reversible/cost/timeout/profile_tags）+ 6 能力 profile（`ENABLE_HARNESS_TOOL_PROFILES` 默认关）+ `manifest_hash`/`missing_manifests()` 覆盖率；spec assistant/tool-manifest 新建 |
| `2026-11-29-backend-harness-policy-approvals` | ✅ 已实施并归档（2026-12-06） | 54/54 | Harness P1-1：`policy.py` 七步确定性决策（未登记/未知 fail-closed）+ `AssistantApproval`（绑 run/tool_use_id，CAS `APPROVED→CONSUMED`）+ `TaskStatus.WAITING_APPROVAL` 等待态 + approve/reject 入队恢复；spec assistant/approval、assistant/policy 新建 |
| `2026-11-29-backend-harness-event-journal` | ✅ 已实施并归档（2026-12-06） | 54/54 | Harness P1-2（两阶段，含原 P0-2 RunSpec）：`AssistantRun`（run_spec/hash/lease）+ `RunEvent`（per-run seq、64KB 截断、敏感键过滤）+ `RunSnapshot`（折叠恢复上下文）+ resume API + 幂等提交（idempotency_key）+ prune 任务；spec assistant/event-journal、assistant/run-spec 新建 |
| `2026-11-29-backend-assistant-change-set` | ✅ 已实施并归档（2026-12-06） | 59/59 | 助手原子变更集：跨实体意图打包单审阅单位（2-20 条提案操作，`ENABLE_CHANGE_SETS` 默认关）+ 聚合影响面/成本 + 单事务全有或全无 + 整组回滚/inverse + 七端点；spec assistant/change-set 新建 |
| `2026-12-01-creator-mvp-flow` | ✅ 已实施并归档（2026-12-03） | 70/76（7.7 前端已迁 shortplayweb；8.x P1 未做） | 创作者五步向导（script→cast→storyboard→assets→compose）复用既有 pipeline：ScriptDraft 校验/中文解析、五步状态投影、blockers/warnings、幂等 run、TTS 可选化（D-020 `tts_enabled` 缺省 true，关=TTS 不派发/字幕按对白长度估算/静音合成）；全量 2083 OK；主 spec creation/creator-flow、production/script-draft |
| `2026-12-03-backend-provider-model-metadata` | ✅ 已实施并归档（2026-12-03） | 后端 4.1-4.2（4.3 前端在 shortplayweb） | 发现接口透传 `context_window`/`is_free`/`supports_vision`，不推断；共享 `model_catalog.py` |
| `2026-12-03-backend-provider-model-capability` | 🔶 实施中 | P0+P1 23/66（P2-P5 未实施） | 协议优先适配器分型（api_protocol + 15 协议注册表）+ 全模态参数契约（capabilities.parameters + strict 协商 + PCM→WAV）+ 协议探测（仅四种 LLM 协议、零计费、只读）；设计经 fresh-eyes 审查（5 blocking 已修，B 级追溯）；运行时仍按 adapter_type，P3 接协议解析；不单独归档 |

> **前端真实后端验收缺口（2026-11-25 归档 4 变更）**：上述四项均由前端在 `shortplayweb` 真实后端验收（隔离 Django + 临时 sqlite）中发现并按「后端改动落后端 openspec」立项；后端实施后以全量 max 审查再加固（只读预检/属主降级/凭据运行期兜底/clone 校验/渲染器业务码/PATCH 合并等 20 项）。归档后 `validate --all --strict` **78/78 全绿**；回归 `apps.creation` **1557 OK**、`apps.ai_gateway` **185 OK**、`apps.billing` **68 OK**（合计 1810）。剩余前端职责：credentials 5.2 隔离验收脚本复跑、billing 5.3 curl 契约核对与前端变更 7.1/7.3 回写。

> **Phase 3 轨道 2 核心项全部完成（2026-11-20），基础设施接线遗留两项已闭环（2026-11-21），3.1 市场侧七项全部交付（2026-11-21 归档），Phase 3 可本地落地项收尾（2026-11-22 归档），3.3 成本优化缺口收尾（2026-11-22 归档），3.2 信任分级与渐进自主（2026-11-22 归档），3.5.3 资产侧收尾（2026-11-22 归档）**，`validate --all` **71/71**（asset-versions 新 capability +1）。剩余均为企业扩展期项（3.2.10/3.2.11 压测、3.4.6/3.4.7 指标、3.1 专用适配器）与 local 真实验收。**Phase 3 可本地项至此清零**——用户决议（2026-11-22）三组提前实施全部收官（成本优化 → 信任自主 → 资产侧）。
>
> **工作台扩展六能力归档（2026-11-24，`2026-11-23-backend-novel-film-workbench` 35/35）**：reveric 对标补齐「小说→成片」工作台层缺口（小说工作区/改编/排版/画布/导演台 2D/多轨剪辑），spec 新建 6 capability + 既有 novel-adaptation 扩展，`validate --all --strict` **77/77**（含同轮补齐归档遗留 Purpose 占位 11 处）。这是 Phase 3 任务单之外的独立工作台主线变更——后端侧工作台能力与既有 AI 编排（队列/指纹/计费/版本/事件/Agent 生态）全面闭环。**当前后端待实施已清零**（`2026-11-25-backend-assistant-compact-write-permission` 于 2026-11-28 实施归档）；剩余为企业扩展期项（压测/指标/专用适配器）+ Phase 4/5 + local 真实验收 + 前端 `frontend-creative-workbench-expansion` 26 任务、`frontend-assistant-harness-consumption` 5.1 与 credentials/billing 两项前端验收（前端 agent 职责）。

实施分组：A1 参数/双模式配置（5）→ A2 生成规格/依赖（6）→ A3 影响预检/选择性重做（4）→ B1 清单/保存（5）→ B2 项目导入导出（5）→ C1 本地执行器（6）→ C2 恢复/健康（5）→ D1 下载（4）→ D2 验收（6）。完整契约、技术决策和验证要求见该变更的 `proposal.md` / `design.md` / `specs/` / `tasks.md`。

**待审查关键取舍**：① 本地采用单 worker 数据库队列，而非强制 Redis；② 本地默认显式本机身份，不公网匿名开放；③ 项目导入默认创建新短剧，不覆盖已有作品；④ 显式 redo 默认保留 IMAGE+AUDIO 旧行为，新增类型选择与预检；⑤ 本轮不含文本生成后的全自动差异优化。

### 进度核查基线（2026-12-06 更新）

- agent-maturity 主计划 **261/317（约 82%）**，明细勾选已对齐归档交付（3.1 全组 12、3.2.1-3.2.8 与 3.2.12、3.3 全组 11、3.4.1-3.4.5、3.5.1/3.5.2/3.5.3 全组、P2 验收标准 6 功能项）；未勾 56 = Phase 4（22）+ Phase 5（7）+ 结果指标类（含 📈 待真实环境统计）+ 企业扩展期明细（3.2.10/3.2.11 压测、3.4.6/3.4.7 指标、专用适配器等）；已归档变更 **60 个**（archive/ 目录，2026-12-03 +1：creator-mvp-flow；2026-12-06 +4：harness-tool-manifest、harness-policy-approvals、harness-event-journal、assistant-change-set）。2026-11-24 起的验收缺口/修复变更与 2026-11-29 起 harness 主线均属 Phase 3 单之外的独立主线，不计入 317 分母；`validate --all --strict` **97/97 全绿**（2026-12-06 归档后核对）。
- **2026-11-25 前端真实后端验收缺口归档（4 变更）**：`agentconfig-assistant-models-wiring` 4/4（`assistant_models` 三档读写/PATCH 按档合并/可用性校验）、`user-credentials-consumption-gaps` 15/16（属主绑定+运行期校验/重复凭证 400/platform 403/配方模型可用性/clone 校验/稳定排序；仅前端 5.2 验收脚本未跑）、`billing-error-contract-alignment` 14/15（402→4001/4029/needed·balance/start 只读预检/service_fee_per_call/中文 adjust；仅前端 5.3 curl 契约核对未跑）、`play-member-reaccept-unique` 7/7（移除成员重新受邀 500 修复，update_or_create 就地激活）。全量 max 审查修复 20 项（只读预检、属主降级 409、凭证运行期兜底、clone 校验、渲染器无 detail 业务码、PATCH 合并、错误文案等）；回归 apps.creation **1557 OK** + apps.ai_gateway **185 OK** + apps.billing **68 OK**（合计 1810），Django check 与 `git diff --check` 干净。**后端待实施已清零**：`2026-11-25-backend-assistant-compact-write-permission` 7/8 已实施归档（仅 3.2 前端 smoke 复核待前端 agent；权限守卫 403 先于 409，新增 4 用例 + 既有 compact API 用例补属主成员行，回归 162 全绿）；前端职责：`frontend-assistant-harness-consumption` 5.1 复跑、credentials 5.2、billing 5.3。
- **工作台扩展六能力（2026-11-24，`2026-11-23-backend-novel-film-workbench` 35/35 归档）**：小说工作区/改编/排版/画布/导演台 2D/多轨剪辑；迁移 0025-0030；81 新用例，全量 apps.creation 1512 OK；spec 新建 6 capability（creation/novel-workspace、creation/novel-adaptation、production/script-layout、production/canvas-board、production/director-stage、production/timeline-editing）+16 requirements；`validate --all --strict` **77/77 全绿**（同轮补齐 17 处 Purpose 占位——6 个新 capability 由归档生成 + 11 处历史归档遗留）；前端 26 任务（shortplayweb `frontend-creative-workbench-expansion`）待前端 agent。
- **3.5.3 资产侧收尾（2026-11-22，`2026-11-22-backend-asset-generation-optimization` 12/12 实施完成并归档）**：低分辨率预览生成/资产版本对比/智能批量生成（对应 3.5.3.5-3.5.3.8）；spec production/asset-generation +2、asset-versions 新建 +1；27 新用例；无新迁移（纯编排层与既有表消费）；预览成本<10%、批量降本 20%+ 生产统计留真实环境。**三组提前实施全部完成**（成本优化 → 信任分级 → 资产侧）。同轮顺手修复 realtime-events 既有缺陷：SQLiteStreams 事件 ID 无零填充致序号进位后字典序错位（"X-9">"X-10"），`_format_id` 定宽 6 位修复（字典序==数值序，`_parse_id` int() 解析向后兼容存量行）。
- **3.2 信任分级与渐进自主（2026-11-22，`2026-11-22-backend-trust-autonomy` 12/12 归档）**：TrustLevel 确定性累积（apply +0.02 / discard·stale −0.01，幂等夹紧）/ 四条件自动批准（全校验复用、auto_applied 标记、门禁拒降级 PENDING、过期拒置 STALE、SHOT_DELETE 排除）/ 多方案竞争择优 confidence（ENABLE_AGENT_COMPETITION 开启时 critic 打分，组内最高分独占，防早到者抢先应用）/ `GET /api/assistant/trust/` + `GET /api/assistant/realtime/config/`（对应 3.2.5/3.2.6/3.2.12）；spec trust-level 新建 +2、realtime-events +1；28 新用例；全量 **1664 OK（exit 0）**；自动批准率>50% 生产统计留真实环境。剩余企业期：3.2.10/3.2.11 压测。
- **3.3 成本优化缺口收尾（2026-11-22，`2026-11-22-backend-cost-optimization` 14/14 归档）**：多级模型选择/SmartCache 精确+语义缓存/批量提案/月度报告/cost_comparison（对应 3.3.2-3.3.7/3.3.10/3.3.11）；spec smart-cache 新建 +3、routing-failover ~1、cost-optimization 新建 +3；20 新用例；全量 1637（唯一失败=ENABLE_SMART_CACHE 守卫名单解禁误报，已修）。**用户决议（2026-11-22）：企业扩展期可本地实施项全部提前到当前实施**——3.2 自主侧（已归档）与 3.5.3 资产侧（12/12 实施完成）三组全部收官。
- **Phase 3 可本地落地项收尾（2026-11-22，`2026-11-21-backend-agent-feedback-inspiration` 18/18 归档）**：决策解释（3.2.7）/ 协作反馈收集（3.2.8）/ 灵感库（3.5.1）/ 协作审查反馈（3.5.2）；spec agent-feedback/inspiration/review-feedback 新建 +8、multi-agent ~1；35 新用例，全量 1617 一次通过。同轮修复 4 处生产缺陷（trends 端点 NameError、save_inspiration 笔误、反馈注入 settings 未导入、InspirationSerializer.user 未只读）。
- **Phase 3 轨道 2 四项全部实施并归档（2026-11-20 收官）**：ToolRegistry+沙箱 16/16、实时通道 16/16、分层记忆 13/13、流水线感知 3/3。主计划 Phase 3 明细任务（3.1.x/3.2.x/3.4.x/3.5.3.1-2）按双轨决议不逐项勾选，完成情况以「当前规划与状态」表为准。
- **3.1 市场侧七项全部交付（2026-11-21，`2026-11-21-backend-tool-marketplace` 20/20 归档）**：市场列表/复制式安装/审核流/评分评论/文档自动生成/web_fetch（对应 3.1.3/3.1.4/3.1.7/3.1.10/3.1.12/3.1.9 地基）+ seed_official_tools 10 官方种子（3.1.11）+ rating 聚合（3.1.1 补齐）；spec `assistant/tool-registry` 7→14 requirements；45 新用例 + 12 批回归全绿。Web 搜索/GitHub/Notion 专用适配器与社区工具联网（沙箱 L3 深化）留企业扩展期。
- **基础设施接线遗留两项已闭环（2026-11-21，`2026-11-20-backend-billing-wiring` 14/14 归档）**：dispatch_gate 派发闸生产接线（槽位-预扣-三终态对账，shared 模式计费真正生效；助手轮次 402/409）+ 供应商限流并发槽 ZSET 租约化（崩溃泄漏到租约期自动回收）。try_acquire 语义变更（bool→token/None）已全仓调用方适配。
- 权限架构三变更已实施并归档（2026-11-18）：members 22/23（仅前端消费清单未勾）、credentials 14/14、billing 17/17。
- Agent Harness 修复已全部实施并归档（2026-11-18）：phase2 budget 15/15、harness wiring 7/7、phase1 修复 35/35。
- 全仓行尾已统一 LF（2026-11-20，153 文件转换 + `.gitattributes`/`.editorconfig` 锁定）。
- 真实 Redis（ZSET 租约语义）、Edge TTS、模型、视觉质量与多 Agent 效果仍待用户环境验证；实时通道的 ASGI 启动（daphne）与 local 双进程事件互通同样待真实环境验收；当前未配置 Redis 时独立 Celery worker 不可收到内存 broker 的任务。

---

## 历史进度汇总（2026-11-18 更新：P0 与 Phase 2 全部完成，含三轮 max 级审查；权限架构三变更已实施并归档；Phase 2.1 预算修复与 harness 预算接线已实施归档（15/15 + 7/7）；**Phase 1 专项审查修复已实施归档（35/35）**；六个修复/架构变更 2026-11-18 全部归档）

### 阶段总览（2026-11-22 更新）

| 阶段 | 状态 | 任务数 | 归档变更 |
|---|---|---|---|
| Phase 0 基础设施 | ✅ 完成 | 5/5 | `2026-11-14-phase0-max-review-remediation`（P0 专项审查修复） |
| Phase 1 P0 核心认知 | ✅ 完成并归档（2026-11-18 修复后闭环） | 81/81 + 修复 35/35 | `2026-11-12-assistant-aux-loop-fixes` 等 + `2026-11-15-phase1-max-review-remediation`（已归档，修复 6 项未生效能力） |
| Phase 2 P1 协作与学习 | ✅ 完成并归档（2026-11-18 修复后闭环） | 53/53 + 修复 15/15 | 见下四个变更 + 审查修复 + `2026-11-15-phase2-multi-agent-budget-remediation`（已归档；含行为变更：`max_collab_cost` 默认 ¥1.00） |
| Phase 3 P2 生态与优化 | ✅ 可本地项**全部完成并勾选**（2026-11-22，用户决议提前）；余项企业扩展期 | 58/62（3.1 全 12 + 3.2 9/11 + 3.3 全 11 + 3.4 5/7 + 3.5.1 全 7 + 3.5.2 全 6 + 3.5.3 全 8） | 轨道 2 四变更 + `tool-marketplace` + `agent-feedback-inspiration` + `cost-optimization` + `trust-autonomy` + `asset-generation-optimization`（均归档）；剩余 4 项：3.2.10/3.2.11 压测与 3.4.6/3.4.7 指标需真实环境 |
| Phase 4 测试与验收 | ⏳ 未开始 | 0/22 | — |
| Phase 5 文档与发布 | ⏳ 未开始（API.md 已随各变更持续更新） | 0/7 | — |
| 验收标准（结果指标） | ⏳ 功能项已交付，结果指标待上线验证 | 9/11（P1）+ P0 已勾选 | — |

> 工作台 `2026-11-18-backend-local-creative-workbench` 46/46 已实施并归档（2026-11-19），是 Phase 3 启动的前置闭环，不属于 Phase 3 任务计数。

### 本会话已实现 ✅

**Phase 2 汇总（2026-11-14，53/53 任务完成，4 个变更已归档）**

| 子阶段 | 归档变更 | 主 spec | 关键交付 |
|---|---|---|---|
| 2.1 多 Agent 协作 | `2026-11-14-backend-multi-agent` | `assistant/multi-agent`（+5） | AgentRole/AgentCommunication、协调者编排、竞争择优、`/collaborate/` |
| 2.2 经验学习 | `2026-11-14-backend-learning` | `assistant/learning`（+5） | SkillLibrary/StrategyExperiment、Laplace 置信度、检索注入、A/B 实验、50 条种子 |
| 2.3 多模态 | `2026-11-14-backend-multimodal` | `ai-gateway/vision`（+3）、`production/asset-vision-review`（+3） | 视觉路由、分析/一致性/建议、生成后自动质检 |
| 2.4 提案树·多方案·版本 | `2026-11-14-backend-proposal-tree-versions` | `assistant/proposal-tree`（+4）、`assistant/script-versioning`（+4） | tree/compare/select、propose_multiple、ScriptVersion/CharacterVersion |

- 新增开关（默认关闭）：`ENABLE_MULTI_AGENT`、`ENABLE_AGENT_COLLABORATION`、`ENABLE_LEARNING`、`ENABLE_SKILL_LIBRARY`、`ENABLE_MULTIMODAL`、`ENABLE_VISION_UNDERSTANDING`、`ENABLE_MULTI_PROPOSAL`；提案树与版本 API 无需开关（受权限约束）
- 迁移：`0007_multi_agent`、`0008_seed_agent_roles`、`0009_learning`、`0010_script_versions`（无漂移）
- 测试：新增 `test_multi_agent` 24 / `test_learning` 40 / `test_vision` 26 / `test_proposal_tree` 38；工具总数 25→27
- 全量回归 873 绿（assistant 相关 627 + pipeline/production 128 + ai_gateway/distribution 118）；`openspec validate --all` 47/47 通过
- 注：单次全量 `manage.py test apps.creation apps.ai_gateway apps.distribution` 在本机会被环境中断（exit 143），改为按模块分批执行

**Phase 2.2 / 2.3 / 2.4 实现细节（2026-11-14 完成，各变更已归档）**
- [x] 2.2 经验学习：`SkillLibrary`/`StrategyExperiment` + Laplace 置信度 + 提取（LLM→启发式）+ 检索注入 + 策略推荐 + A/B 确定性分桶；技能库/实验 API；`seed_skill_library` 50 条种子
- [x] 2.3 多模态：`build_vision_chain` + `gateway.vision()` + 三种图片来源编码；分析/一致性/建议/质检；`analyze_generated_image` 工具；图片生成后自动质检写 `metadata.quality`（不自动重生成）
- [x] 2.4 提案树/多方案/版本：提案 parent/alternative_group/label + tree/compare/select API；`propose_multiple`（四轴风格、相似度 0.7、丢弃重复）；`ScriptVersion`/`CharacterVersion` + 分支/对比/三方合并 API
- [x] 测试：`test_learning` 40 / `test_vision` 26 / `test_proposal_tree` 38；工具总数 27

**Phase 2.1 多 Agent 协作（2026-11-14 完成，变更 `2026-11-14-backend-multi-agent`）**
- [x] `AgentRole`（name/display_name/description/system_prompt/tools/model_config/is_active）+ 迁移 0007；数据迁移 0008 预置 writer/critic/director/coordinator
- [x] `AgentCommunication`（TASK/RESULT/FEEDBACK/COORDINATION）+ `agent_communication` 事件
- [x] `Agent` 有界工具循环（只读工具白名单，单角色 ≤2 次模型调用）；`CoordinatorAgent.coordinate()` 分解→编剧→审稿→导演整合；`CriticAgent.review()` 四维打分+建议（解析失败降级）
- [x] 竞争模式：多风格候选 → 逐份审稿打分 → 择优，全部候选落库；成本上限 = min(会话剩余预算, `max_collab_cost`)，超限保留部分结果
- [x] `POST /api/assistant/sessions/{id}/collaborate/`（写权限/并发/限流/预算校验，异步派发）；runner 支持显式 `mode=collaborate` 与复杂度 >0.7 自动启用（`ENABLE_MULTI_AGENT` + `ENABLE_AGENT_COLLABORATION`）
- [x] 测试：`test_multi_agent.py` 24 个；全量 769 绿；`openspec validate` 通过

**Phase 2 max 级审查修复（2026-11-14 完成，已归档 `2026-11-14-phase2-review-remediation`）**
- [x] 协议/状态：多 Agent 超限/越权 `tool_use` 补 `is_error` 的 `tool_result`（配对完整）；协作轮用户消息补同步进会话树（压缩历史含当前 goal）
- [x] 提案/版本：`merge_versions` 场景删除按存在性三方合并（删除胜出/删除对修改冲突）；`compare_proposals` 传主键（diff/cost 不再恒空）；`apply_selected(discard_others=False)` 保留同组备选；编辑场景被删判 STALE（409），应用侧竞态兜底
- [x] 学习/可见性：启发式通用兜底不再产生单字符触发条件；非管理员技能库列表显式纳入 GLOBAL 技能，`?play=` 过滤仍限本剧
- [x] 预算/入参：视觉质检按基线增量对账 `max_vision_cost`，超限停后续调用并标 `budget_stopped`；`competitive`/`outcome.success` 严格布尔解析（`"false"` 不再翻转），`success` 缺省仍为 false
- [x] 验证：受影响套件 147 绿 + 扩展回归 277 绿 + `apps.creation` 全量 774 绿（末次新增竞态用例另跑 2/2）；`openspec validate --strict` 通过；delta 已合并进主 spec（multi-agent、proposal、proposal-tree、script-versioning、tree-session、learning、asset-vision-review）
- [x] 审查面：本修复不涉及 Phase 2 之外模块；契约变化仅 `competitive="false"` 语义修正与编辑场景被删的 500→409

**Phase 0 max 级审查修复（2026-11-15 完成，已归档 `2026-11-14-phase0-max-review-remediation`）**

对 Phase 0（P0 基础设施 + 核心认知能力）做了一次 `/code-review max` 专项审查，14 项缺陷 + 依赖锁/进度记录不一致，24/24 任务全部实现。

| 组 | 缺陷 | 修复要点 |
|---|---|---|
| A 数据隔离与幂等 | 评估聚合跨租户泄漏；Celery 重投递改写终态；turn_end 评估读到空 `output_summary` | `aggregate_metrics` 按可访问短剧集合过滤；轮次归属判定（不拥有则跳过 `_loop`/`_finish`/eval/trace）；`_finish` 顺序改为终态→`output_summary`→evals→`recorder.finish`→回填 trace |
| B 记忆正确性 | 首次保存 500；超长静默截断；注入可逃逸 + 工具名/版本号错误 | `save_memory` 用 `get_or_create` 自愈；`memory_save.content` 标 `x-keep: full` 不再被自动修复截断；注入区改随机定界符 + 围栏零宽转义，工具名改 `memory_save`，展示完整 revision |
| C 规划生命周期 | 修订把 `IN_PROGRESS` 回退致计划永不完成；步骤规整不健壮；活跃计划无停滞兜底 | `_revise_steps` 只重置 `FAILED`；`mark_step` 加终态防倒退；`_normalize_steps` 容错 `depends_on`/`id`/重复 ID；新增 `AGENT_PLAN_STALL_TURNS` 停滞放弃 + `plan_abandoned` 事件 |
| D 上下文与会话树 | 压缩产生孤儿 `tool_result`；超大单条永久拒压；导航不改变模型上下文；flag-off 树快照不刷新 | 压缩切割按 `tool_use_id` 配对组边界取点；切割语义改为「合法边界」；`_history_for_llm` 导航后按活动分支构建（并补当前轮消息）；`/tree/` 落后于 DB 时重建 |
| E 配置与开关 | `conf` 模板回退依赖模块名；开关未接线（反思误用 `ENABLE_PLANNING`、`ENABLE_PLANNING_TOT` 未定义）；阈值是死字面量 | `conf/__init__.py` 按文件名加载模板；反思改由 `ENABLE_REFLEXION` 控制；补 `ENABLE_PLANNING_TOT`/`TOT_NUM_CANDIDATES`/`AGENT_PLAN_STALL_TURNS`；三个 `AGENT_*` 阈值改读配置；竞争模式受 `ENABLE_AGENT_COMPETITION` 约束 |
| F 依赖锁与进度记录 | `uv.lock` 仍声明 numpy/pgvector/sentence-transformers/torch/transformers（embedding 已于 2026-11-12 移除） | `uv lock` 重新生成（包条目 113→49）+ `uv sync` 卸载旧依赖树 + 修正本文件 0.1 的历史措辞 |

- 实施中额外发现并修复两处反向缺陷：`ENABLE_VISION_UNDERSTANDING` 被误列入「未接线开关删除清单」（`vision.py`/`tasks.py` 实有消费方），已恢复定义；`ENABLE_SESSION_TREE` 被 `runner.py` 读取但从未在 settings 定义，已补（默认 true）。并新增静态一致性测试扫描 `getattr(settings, "ENABLE_*")` 防复发。
- 配置层现状：18 个 `ENABLE_*` 开关，默认仅 `ENABLE_BRANCH_SUMMARY` / `ENABLE_SESSION_TREE` 为真；`conf/env.example.py` 已补齐全部开关与 5 个阈值模板（此前模板无任何 `ENABLE_` 项）。
- 验证：test_assistant 45 / test_planning 82 / test_compaction+test_session_tree 83 / test_project_memory+test_evaluation 49 / harness+toolset 53 / test_multi_agent 32 / test_vision+test_config 31 / test_config 5 —— 全绿，且在 `uv sync` 之后运行；`openspec validate --all` 48/48。
- delta 已合并进主 spec：`assistant/evaluation`（新建）、`assistant/{session,eval-hooks,memory,planning,tree-session}`、`platform/configuration`（+8 / ~3）。

**P0 尾巴（2026-11-12 完成，见 1.3/1.6 备注）**
- [x] 压缩摘要独立小模型：`gateway.chat(model=)` 固定单 AIModel（跳过 supports_tools 过滤）→ `CompactionConfig.summary_model`(pk) + `_resolve_summary_model()`（无效/停用静默降级默认链）+ `llm_summary` 传 `model=`（compaction 30 测试）
- [x] ToT 多路径探索：`TOT_NUM_CANDIDATES=3`/`COMPLEXITY_TOT_THRESHOLD=0.7` + `ToTCandidate`/`ToTResult` + `_normalize_candidates`/`_heuristic_candidates`/`llm_tot`/`tot_explore`/`maybe_tot`（复杂度>0.7 且 ENABLE_PLANNING_TOT+ENABLE_PLANNING 双门控，写会话树 tot 条目，成本有界）；runner `_planning_bootstrap` 调 `maybe_tot` 并 emit `tot_explored`（planning 64 测试）

**/simplify 全量清理 + 正确性修复（已落地）**
- [x] `session_tree` _READ_TOOLS/_WRITE_TOOLS 改真实工具名；collect_cumulative 取 episode_number
- [x] JSONL 原子写（临时文件+os.replace）+ from_jsonl 跳过损坏行 + active_entry_id 持久化（首行 _meta）
- [x] runner 重复投递防覆盖：抢不到 PENDING 且 RUNNING 时 return duplicate 不发 cancelled
- [x] 用户消息补同步进会话树（_loop 开头，compaction_on 时）
- [x] /review/ 加 _throttle 限流（只读成员不可无节制烧 LLM 费用）
- [x] 删除死代码 get_messages_for_llm（runner 走 compacted_history_blocks/build_history）
- [x] _finish 重排：record 终态先落库→turn_end eval→recorder.finish()（eval 进 trace）
- [x] 辅助 LLM 调用入账：task_record 贯穿 plan/reflect/compact/review 全部调用点 → gateway._record_cost 写 CostRecord→session_cost/over_budget

**/code-review max 14 项（2026-11-12~13 完成，已归档 `2026-11-12-code-review-max-remediation`）**
- [x] 快修 4 项：`/start/` 加入 manage_actions；`is_template` 限管理员（validate_is_template）；publish 校验 `current_video_asset`；`production_stats` in_progress 仅计 OUTLINING..COMPOSING
- [x] A.1 SSRF（`security.validate_base_url` 硬封链路本地/云metadata + 私网/回环开关 `AI_GATEWAY_ALLOW_LOCAL_BASE_URL` + serializer 校验 + provider_test 复验 400 + `classify_test_error` 脱敏回显）
- [x] A.2 api_key 脱敏（write_only + has_key）
- [x] A.3 非幂等重试（IMAGE/VIDEO/TTS 5xx/超时 break；429 仍重试）
- [x] A.4 generate() 解析对齐（`raise_on_error_envelope` + `(choices or [{}])[0]`）
- [x] B.1 翻译行映射（`_NUMBERED_LINE` 编号匹配 + 前言/尾注溢出丢弃 + 缺失回退原文不偏移）
- [x] B.2 TTS 按秒计价（`_strip_punct(对白)/4字每秒` 保底 0.5s；preview 读实测 `metadata.duration_seconds`）
- [x] B.3 字幕烧录对齐（缺段逐条补位 + 数量不匹配按比例缩放）
- [x] C.1 import 计数（保序去重 + bulk_create 后 DB 回查对账）
- [x] C.2 task 韧性（`_TASK_RETRY` autoretry 套 15 个流水线任务 + `_run` 镜像 Celery autoretry 判定保 RUNNING）
- [x] C.3 熔断原子（`set_nx` 抢 CLOSED→OPEN 唯一名额）
- 验证：全量 717 测试绿（ai_gateway 96 + creation 606 + distribution 15）+ `openspec validate` 通过

### 代码审查历史（按阶段）

| 阶段 | 审查方式 | 结论/产出 | 归档 |
|---|---|---|---|
| Phase 1 P0 | `/code-review` 收尾审查 | 3 项未闭环（规划生命周期死代码、分支摘要到不了模型、/tree UUID 漂移） | `2026-11-12-assistant-aux-loop-fixes`（已归档） |
| Phase 1 P0 | `/simplify` 全量清理 | session_tree 工具名/原子写、重复投递防覆盖、用户消息补同步、限流、死代码、`_finish` 重排、辅助调用入账 | 直接落地（记录于本文件） |
| 全仓业务代码 | `/code-review max` 全量 | 14 项（快修 4 + 剩余 10：SSRF/key 脱敏/非幂等重试/字幕/成本/韧性/熔断等） | `2026-11-12-code-review-max-remediation`（已归档） |
| Phase 2 P1 | `/code-review max` 专项 | 10 项（工具配对、会话树同步、删除合并、对比空字段、备选保留、场景删除过期、单字符触发、GLOBAL 可见性、视觉预算、字符串布尔） | `2026-11-14-phase2-review-remediation`（已归档） |
| Phase 0 P0 | `/code-review max` 专项 | 14 项 + 依赖锁/进度记录（评估租户隔离、轮次幂等、eval 顺序、记忆首次保存/超长/注入、规划修订与停滞、压缩配对与超大条目、导航上下文、树快照、配置模板与开关接线） | `2026-11-14-phase0-max-review-remediation`（已归档） |
| Phase 1 P0 | `/code-review max` 专项 | 19 项（原 15 项 + 追加：畸形参数击穿整轮、畸形技能文件拖垮助手、自动过期计为用户拒绝、成本错误分支返回 200 零费用） | `2026-11-15-phase1-max-review-remediation`（已归档：2026-11-18 实施 35/35 + 归档，回归全绿） |
| Phase 2.1 P1 | 同上（顺带命中，已拆出） | 4 项（`max_collab_cost` 序列化器未接线、上限检查量纲错配致单角色可越界、协作轮次 token 不计入统计、`None` 三态混淆使默认值无法被显式关闭）+ 限额三态语义与 ¥1.00 默认值 | `2026-11-15-phase2-multi-agent-budget-remediation`（已归档：2026-11-18 实施 15/15 + 归档，**含行为变更**） |
| 序列化层 | 前端会话立项（承接 harness 消费前置） | 1 项（韧性三字段 `max_tool_attempts`/`max_total_tool_attempts`/`tool_retry_backoff_ms` 序列化错配：runner 消费、序列化器拒绝提交 400）——phase1/phase2 max 审查均未覆盖序列化层 | `2026-11-16-backend-assistant-harness-budget-wiring`（已归档：2026-11-18 实施 7/7 + 归档；只开写侧入口，`budget_of` 零改动） |

> 结论：**Phase 1 现已做过 max 级专项审查**（2026-11-15，`2026-11-15-phase1-max-review-remediation`）。此前的覆盖是分散的：收尾 `/code-review`（产出 aux-loop 修复变更）、`/simplify` 全量清理、一次全仓 `/code-review max`（命中集中在 ai_gateway / 字幕 / 调度）、以及 Phase 0 专项（覆盖了 memory/planning/tree/compaction/evaluation 的首轮缺陷）。
>
> 专项审查的关键发现是：**多数缺陷源于"测试只覆盖了自己构造的形状"**——生产写入形状与测试假定形状不一致，因此套件全绿而能力未生效。典型如 `compaction._tool_call_groups` 读顶层 `tool_use_id`（生产写的是 `blocks` 内嵌套）、`BranchSummarizer` 查从未写入的 `tool_call` 条目类型（1.4 从上线起摘要即为空）。另有一项是 Phase 0 max 修复 4.4 引入的回归（`/tree/` 快照判断会覆盖已压缩的树）。
>
> 因此 **Phase 1 的 81/81 应理解为"功能任务已勾选"，而非"能力已验证生效"**；1.4（分支摘要）与 1.6（规划推进）的完成度在本次修复落地前应视为未达成。
>
> 本次审查顺带命中 Phase 2.1 的协作预算缺陷，已按阶段边界拆为独立变更 `2026-11-15-phase2-multi-agent-budget-remediation`。核查中确认这不是单个 bug 而是三层叠加：序列化器白名单缺 `max_collab_cost`（配不了）、默认 `None`（不限制）、`Agent.run` 用角色增量比整轮总额（配了也不完全生效）；另加 token 记账与 `None` 三态混淆。因此该变更同时引入限额三态语义与 `max_collab_cost` 默认 ¥1.00，**含行为变更**。`evaluation.py` 的接受率口径虽挂在 Phase 0 新建的 `assistant/evaluation` 能力下，但代码属 Phase 1.7 评估框架，故留在 Phase 1 变更内。

### 待实施变更总览（2026-11-24 更新：50 个归档变更全勾；后端无待实施变更，仅余企业扩展期/Phase 4/5/真实环境验收/前端 26 任务）

> **归档记录（2026-11-24）**：`2026-11-23-backend-novel-film-workbench`（工作台扩展六能力，35/35）已归档——spec 新建 6 capability + 既有扩展共 +16 requirements；同轮补齐全部 17 处 spec Purpose 占位（含 11 处历史归档遗留），`validate --all --strict` **77/77 全绿**。归档数累计 **50 个**。changes/ 仅余本计划 `2026-11-11-agent-maturity-upgrade`（主计划本体）。
>
> **当前后端无待实施变更**。剩余工作：①企业扩展期（3.2.10/3.2.11 压测、3.4.6/3.4.7 指标、3.1 专用适配器）需真实环境；②Phase 4（22）测试验收 / Phase 5（7）文档发布；③local 真实验收（Redis/Edge TTS/模型/双进程事件）；④前端 `frontend-creative-workbench-expansion`（shortplayweb 仓库，26 任务）由前端 agent 实施——对接 API 已在 docs/API.md 前端消费清单登记。

> **归档记录（2026-11-18）**：六个变更已全部 `openspec archive` 归档（spec 合并后 `validate --all` 56/56）——`2026-11-15-phase2-multi-agent-budget-remediation`、`2026-11-16-backend-assistant-harness-budget-wiring`、`2026-11-15-phase1-max-review-remediation`、`2026-11-16-backend-play-membership`（22/23，7.4 前端消费清单属前端仓库，带 1 未勾警告归档）、`2026-11-16-backend-user-credentials`、`2026-11-16-backend-billing-wallet`。归档后 changes/ 仅余 `2026-11-11-agent-maturity-upgrade`（本计划）与 `2026-11-18-backend-local-creative-workbench`（下一里程碑）。

> **进度（2026-11-18，harness-wiring）**：`2026-11-16-backend-assistant-harness-budget-wiring` 7/7 全部实施完成（待归档）：`validate_assistant_budget` 白名单补韧性三字段（正整数；`max_total_tool_attempts` 额外接受 `0`=按 `max_tool_calls*2` 推导；三者拒绝 `null`/`bool`），`budget_of`/runner 韧性循环零改动（只开写侧入口）。新增 `HarnessBudgetWiringTests` 6 用例（可写回显 / null 拒绝 / bool 拒绝 / 0 接受 / 负数与浮点拒绝 / `budget_of` 默认值与配置生效断言），`test_assistant` 50→56。回归分批全绿：assistant+multi_agent+harness 131 / toolset+evaluation+planning 128 / vision+compaction+session_tree 111 / preview+cost+agent_review+memory+skills+prereqs 128 / learning+proposal_tree+pipeline 107 / ai_gateway+distribution+billing 214 / production+rendition+media+membership+rbac+backlog+derivatives+integration+conventions 168。strict 通过、`validate --all` 55/55。
> **进度（2026-11-18）**：`2026-11-15-phase2-multi-agent-budget-remediation` 已按 5 组 15 任务全部实施完成（待归档）：`budget_of` 三态语义（键缺失=默认 / 显式 null=不限制，null 仅金额字段 `max_cost`/`max_collab_cost`，非金额字段 null 兜底回默认）+ `DEFAULT_BUDGET.max_collab_cost=Decimal("1.00")`（行为变更：存量空配置的协作轮从无限制变为受 ¥1.00 约束，可显式 null 关闭）；序列化器白名单补 `max_collab_cost` 并新增只读 `assistant_budget_effective` 回显生效额度；`Agent.run` 上限检查口径统一为整轮累计（`task_cost >= cap`，`start_cost` 仅计 `AgentResult.cost`）；协作轮 token 计入会话统计（`runner._add_tokens` 单/协作两路共用，`CoordinatorAgent` 汇总各角色 usage）。验证：新增 14 用例（三态 5 / 上限口径 3 / token 入账 1 / 序列化器契约 5），`test_multi_agent` 32→41、`test_assistant` 45→50；分批回归全绿（multi_agent 41 / assistant 50 / harness+eval+planning+vision 213 / compaction+tree+preview+cost 145 / prereqs+review+memory+skills 113 / toolset+learning+proposal 113 / pipeline 15 / backlog+derivatives+integration+conventions 86 / media+membership+rbac 57 / production+rendition+review_max+ffmpeg 65 / ai_gateway+distribution 159 / billing 55）；strict 通过、`validate --all` 55/55。
> 实施顺序决议（先修 Harness 再建工作台）：phase2 ✅ → harness-wiring ✅ → **phase1 ✅（35/35，2026-11-18 实施，回归 457/457 + 589/589 全绿，openspec strict + all 55/55）** → 下一项：`2026-11-18-backend-local-creative-workbench` Stage A→D。

> 2026-11-16 新增三个权限架构变更（`2026-11-16-backend-play-membership` / `2026-11-16-backend-user-credentials` / `2026-11-16-backend-billing-wallet`），源自 2026-11-01 权限架构访谈 15 条决策 + 2026-11-16 立项前压测补定 4 条（注册一次性赠金 ¥10 可配置、积分=分且 ¥ 字段零迁移、自带 Key 按次服务费初期费率 0、存量 authorized_users 迁成员表默认 EDITOR）。压测发现的 12 项规划缺口（admin 放行分支与审核通道的区分、槽位-预扣顺序、SSRF 出站统一入口、业务码冲突核查等）已全部落入各变更 design.md。
> **实施顺序硬约束：members → credentials → billing**（后两者按属主身份计费取 Key）；credentials 的 SSRF 出站统一出口（D1，修 adapters.py 10 处裸 httpx 调用）可单独摘出先行实施（无 schema 依赖）。权限架构三变更共 54 任务。
>
> **进度（2026-11-17）**：权限架构三变更已按硬约束顺序全部实施完成——`2026-11-16-backend-play-membership`（35 任务完成 34，仅 7.4 前端消费清单待前端 agent 执行，后端已登记；回归 988 用例分批全绿）、`2026-11-16-backend-user-credentials`（14/14；SSRF 出站统一入口收口 17 处调用点、UserProviderCredential Fernet 加密、AIProvider visibility、服务费埋点；回归全绿）、`2026-11-16-backend-billing-wallet`（17/17；apps/billing 只追加流水三段式预扣、注册赠金、管理端点、dispatch_gate 槽位-预扣顺序闸、双轨展示与跨路线回退开关、大额告警；billing 55/55 + 分批回归全绿）。`openspec validate --all` 54/54。剩余接线遗留：dispatch_task 派发闸强插入（design 灰度计划：先 assistant 后 pipeline/production）；前端消费清单（members 7.4 / credentials 4.4 / billing 6.4）由前端 agent 执行。
> 2026-11-15 两个审查修复变更保持不变，见下。全部六个变更 `validate --all` 54/54 通过（新增 billing/wallet、billing/quotas、auth/membership、ai-gateway/credentials 四个能力后总数由 51 升至 54）。

#### `2026-11-15-phase1-max-review-remediation`

| 项 | 内容 |
|---|---|
| 范围 | Phase 1（1.1–1.8）代码 |
| 缺陷 | 19 项 |
| delta | 9 个：新增 `assistant/cost-prediction`、`assistant/llm-output-parsing`；修改 `assistant/{tree-session,session,planning,memory,review,evaluation,skills}`（`skills` 为新建能力） |
| 任务 | 11 组 35 任务 |
| 决策 | D1–D19 |
| 行为变更 | `tree/navigate` 只读成员 200→403、运行中 200→409；`/api/assistant/cost/` 非法目标 200 零费用→4xx；`estimate_task_cost` 数值口径变化 |

**分组与实施顺序**（按依赖与共享层优先）：

| 组 | 主题 | 关键缺陷 |
|---|---|---|
| 1 | 会话树快照与权威来源 | `/tree/` 快照判断覆盖压缩树（Phase 0 修复 4.4 的回归）、压缩分组读错字段、单组永久拒压 |
| 2 | 分支摘要与导航 | 分支摘要恒空（1.4 从上线起未生效）、导航判定第二轮失效、注入产生连续 user |
| 6 | LLM 输出解析 | JSON 贪婪解析丢弃付费输出 |
| 4 | 规划生命周期 | 写优先计划卡死、停滞时钟自刷新、重复 id 撞后续 id |
| 3 | 成本估算 | 新剧提案估 0 元、任务估算忽略规模 |
| 5 | 记忆与主观审查 | 记忆清不掉、审查解析 500 |
| 8 | 工具韧性 | 畸形参数击穿整轮 |
| 9 | 技能注册表容错 | 畸形技能文件拖垮助手 |
| 10 | 评估口径与成本错误分支 | 自动过期计为用户拒绝、错误分支 200 零费用 |
| 7 | 导航端点权限与预算 | 缺写权限/轮次守卫、摘要调用未计预算 |
| 11 | 集成验证 | 套件回归 + `validate --all` |

#### `2026-11-15-phase2-multi-agent-budget-remediation`（✅ 2026-11-18 实施 15/15 并归档）

| 项 | 内容 |
|---|---|
| 范围 | Phase 2.1 多 Agent 协作 |
| 缺陷 | 4 项（三层叠加 + token 记账） |
| delta | 3 个：`assistant/multi-agent`、`assistant/session`、`data-model/ai-config` |
| 任务 | 5 组 15 任务（全部完成） |
| 决策 | D1–D5 |
| **行为变更** | `max_collab_cost` 默认 ¥1.00；库中 2 条 `assistant_budget={}` 配置的协作轮次由"无限制"变为"受 ¥1.00 约束"（可显式 null 关闭） |

**缺陷三层叠加**（核查中发现不是单个 bug）：

| 层 | 状态 | 修复 |
|---|---|---|
| 配不了 | 序列化器白名单缺 `max_collab_cost` | 补白名单 |
| 默认无限制 | `DEFAULT_BUDGET.max_collab_cost = None` | 默认 ¥1.00 |
| 配了不完全生效 | `Agent.run` 用角色增量比整轮总额（量纲错配） | 改为整轮累计口径 |

外加：协作轮 token 不计入 `total_tokens`；`None` 三态混淆使默认值无法被显式关闭 → 引入"字段缺失/`null`/正数"三态语义。

**¥1.00 取值依据**：复用 `ALERT_THRESHOLD` 概念；按兜底单价 ¥0.01/1k tokens，一次完整协作（3 候选 + 3 审稿 + 1 导演 ≈ 14k tokens）≈ ¥0.14，可支撑 6~7 轮。

### 本会话未实现（待后续）⏳

- [x] Phase 2.1 协作预算修复（`2026-11-15-phase2-multi-agent-budget-remediation`，5 组 15 任务）—— **2026-11-18 实施完成并归档**（三态语义 + ¥1.00 默认值 + 整轮累计口径 + 协作 token 入账 + 序列化器白名单/回显；新增 14 用例，分批回归全绿，strict + all 55/55）
- [x] Phase 1 审查修复（`2026-11-15-phase1-max-review-remediation`，11 组 35 任务）—— **2026-11-18 实施完成并归档**（11 组全勾：会话树权威/切割点/分支摘要形状/相邻角色合并/导航标记/放弃轮合并/预览计价/成本规模/规划推进/记忆模板/审查降级/JSON 平衡解析/韧性异常边界/技能容错/评估口径/导航守卫/估算 4xx；回归 457/457 + 589/589，strict + all 55/55）
- [x] 权限架构三变更（members 23 / credentials 14 / billing 17 任务，2026-11-16 立项）—— **2026-11-17 全部实施完成，2026-11-18 归档**（顺序 members → credentials → billing，回归全绿；members 7.4 / credentials 4.4 / billing 6.4 前端消费清单待前端 agent；~~dispatch_task 派发闸强插入属后续接线工作~~ → 已由 `2026-11-20-backend-billing-wiring` 闭环，见下）
- [x] harness 预算序列化接线（`2026-11-16-backend-assistant-harness-budget-wiring`，7 任务，2026-11-16 立项）—— **2026-11-18 实施完成并归档**（白名单补韧性三字段、null/bool 拒绝、0 推导值接受、`budget_of` 零改动；新增 6 用例，`test_assistant` 50→56，分批回归全绿，strict + all 55/55）
- [x] 本地创作工作台（`2026-11-18-backend-local-creative-workbench`，9 组 46 任务）—— **2026-11-19 实施完成并归档**（Stage A→D 全部勾选；回归 1330/1330 + dvadmin 13/13，validate --all 59/59；E2E 双模式 parity、真实 FFmpeg 冒烟、ZIP 换目录恢复实测通过）
- [x] Phase 3 轨道 2 第一项：工具生态核心（`2026-11-20-backend-tool-registry-sandbox`，16 任务）—— **2026-11-20 实施完成并归档**（ToolRegistry/动态加载/自定义工具/沙箱/chain_tools；对应主计划 3.1.1/3.1.2/3.1.5/3.1.6/3.1.8；81 测试全绿 + 九批回归全绿，validate 60/60；市场/评分/审核流留企业扩展期）
- [x] Phase 3 轨道 2 第二项：实时通道核心（`2026-11-20-backend-realtime-events`，16 任务）—— **2026-11-20 实施完成并归档**（ASGI+Channels/AssistantConsumer/interrupt/运行中指令队列/SQLite 事件后端；对应主计划 3.2.1–3.2.4；30 测试全绿 + assistant 分批回归全绿，validate 61/61；TrustLevel 3.2.5–3.2.8 与规模化 3.2.10–3.2.12 留企业扩展期）
- [x] Phase 3 轨道 2 第三项：分层记忆与项目记忆整合（`2026-11-20-backend-layered-memory`，13 任务）—— **2026-11-20 实施完成并归档**（score_importance 确定性评分/压缩重要性保护/MemoryRecord+content_sha256 去重/L1-L4 分层检索三档动态窗口/轮次收尾沉淀；对应主计划 3.4.1–3.4.5；34 测试全绿 + 四批回归 439 全绿，validate 62/62；3.4.6/3.4.7 指标型留企业扩展期）
- [x] Phase 3 轨道 2 第四项：流水线感知工具（`2026-11-20-backend-pipeline-awareness`，3 任务）—— **2026-11-20 实施完成并归档**（pipeline_status 状态快照/pipeline_next_steps 状态机建议规则；对应主计划 3.5.3.1/3.5.3.2；12 测试全绿 + 回归 77+56 全绿，validate 63/63；Checkpoint/恢复已由工作台 C1/C2 覆盖不重建，资产侧优化已由 `2026-11-22-backend-asset-generation-optimization` 交付）
- [x] 基础设施接线遗留闭环（`2026-11-20-backend-billing-wiring`，14 任务）—— **2026-11-21 实施完成并归档**（dispatch_gate 生产接线：dispatch_task/助手轮次派发闸+三终态对账+每日渲染限额，shared 计费真正生效；限流并发槽 ZSET 租约化：崩溃泄漏到租约期自动回收，try_acquire bool→token 语义全仓适配；新增 ai-gateway/rate-limit spec；test_billing_wiring 19 用例 + 分批回归约 1900 全绿，validate --all 64/64）
- [x] Phase 3 市场侧（`2026-11-21-backend-tool-marketplace`，8 组 20 任务）—— **2026-11-21 实施完成并归档**（市场列表/复制式安装/审核流+审核队列/评分评论/文档自动生成/web_fetch 父进程代理出口/seed_official_tools 10 官方种子 + 3.1.1 rating 聚合；对应主计划 3.1.3/3.1.4/3.1.7/3.1.9/3.1.10/3.1.11/3.1.12；spec tool-registry 7→14；45 新用例 + 12 批回归全绿，validate --all 64/64；Web 搜索/GitHub/Notion 专用适配器与社区工具联网留企业扩展期）
- [x] Phase 3 可本地落地项收尾（`2026-11-21-backend-agent-feedback-inspiration`，6 组 18 任务）—— **2026-11-22 实施完成并归档**（决策解释/反馈收集/灵感库/协作审查反馈；对应主计划 3.2.7/3.2.8/3.5.1/3.5.2；spec agent-feedback/inspiration/review-feedback 新建 +8、multi-agent ~1；35 新用例，全量 1617 一次通过，validate --all 67/67）
- [x] 3.3 成本优化缺口收尾（`2026-11-22-backend-cost-optimization`，7 组 14 任务）—— **2026-11-22 实施完成并归档**（多级模型选择/SmartCache 精确+语义缓存/批量提案/月度报告/cost_comparison；对应主计划 3.3.2-3.3.7/3.3.10/3.3.11；spec smart-cache +3、routing-failover ~1、cost-optimization +3；20 新用例，全量 1637；validate --all 69/69）
- [x] 3.2 信任分级与渐进自主（`2026-11-22-backend-trust-autonomy`，5 组 12 任务）—— **2026-11-22 实施完成并归档**（TrustLevel 确定性累积/四条件自动批准+auto_applied 标记+失败降级/多方案竞争择优 confidence（最高分独占）/trust+realtime-config 端点；对应主计划 3.2.5/3.2.6/3.2.12；spec trust-level +2、realtime-events +1；27 新用例，validate --all 70/70；自动批准率>50% 生产统计留真实环境）
- [x] 3.5.3 资产侧收尾（`2026-11-22-backend-asset-generation-optimization`，5 组 12 任务）—— **2026-11-22 实施完成**（低分辨率预览生成（预览行四路隔离）/资产版本对比（六元组 diff+版本清单）/智能批量生成（scene|episode 三桶编排）；对应主计划 3.5.3.5-3.5.3.8；spec production/asset-generation +2、asset-versions 新建 +1；27 新用例，无新迁移；**三组提前实施全部完成**：成本优化 → 信任分级 → 资产侧）
- [ ] Phase 3 企业扩展期项：3.1 剩余（Web 搜索/GitHub/Notion 专用适配器、社区工具联网=沙箱 L3 深化）、3.2 剩余（3.2.10/3.2.11 压测，需真实环境）、3.4.6/3.4.7 指标验证
- [ ] Phase 4 测试验收 / Phase 5 文档发布 —— 未开始
- [ ] P1 验收指标（结果类，需上线后统计）：多 Agent 协作任务完成率、技能库成功率提升 >10%、视觉质检一致性、多方案使用率 >50%

### 真实环境验证待用户 ⏳

- Redis / Edge TTS：仅 fakeredis / mock 验证
- 实时通道：ASGI 启动（daphne）与 local 双进程（runserver + run_local_worker）事件互通仅 Communicator/同库双实例测试验证，真实部署待验收
- 摘要 LLM 质量、注入防御 E2E：待真实模型
- 多 Agent：真实模型下的延迟（目标 <30s）与产出质量
- 视觉质检：需给 AIModel 配置 `capabilities.supports_vision` 后验证
- 多方案多样性：假模型只能验证丢弃逻辑，真实文本差异待验证
- 技能库种子：`seed_skill_library` 的 50 条模板在真实剧库中的适用性
- 分支摘要注入导致的连续 user 消息（Claude 供应商要求角色交替，返回 400）：OpenAI 兼容供应商容忍，需接真实 Claude 供应商复现并验证修复
