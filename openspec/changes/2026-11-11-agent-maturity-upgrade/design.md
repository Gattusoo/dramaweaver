# Design

## Overview

    ┌─────────────────────────────────────────────────────────────┐
    │                    Agent Maturity Upgrade                     │
    ├─────────────────────────────────────────────────────────────┤
    │  P0 (短期): 核心认知能力                                      │
    │  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐       │
    │  │ Memory      │  │ Planning     │  │ Evaluation   │       │
    │  │ System      │  │ Engine       │  │ Framework    │       │
    │  └─────────────┘  └──────────────┘  └──────────────┘       │
    ├─────────────────────────────────────────────────────────────┤
    │  P1 (中期): 协作与学习                                        │
    │  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐       │
    │  │ Multi-Agent │  │ Learning     │  │ Multimodal   │       │
    │  │ System      │  │ Mechanism    │  │ Understanding│       │
    │  └─────────────┘  └──────────────┘  └──────────────┘       │
    ├─────────────────────────────────────────────────────────────┤
    │  P2 (长期): 生态与优化                                        │
    │  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐       │
    │  │ Tool        │  │ Real-time    │  │ Cost         │       │
    │  │ Ecosystem   │  │ Collaboration│  │ Optimization │       │
    │  └─────────────┘  └──────────────┘  └──────────────┘       │
    └─────────────────────────────────────────────────────────────┘

现有assistant循环扩展为（**对齐Pi Agent和Claude Code的设计**）：

    run_assistant_turn(record_id):
      # 1. 初始化
      session_tree = SessionTree(session)  # 树状会话（P0新增，学习Pi Agent）
      planner = PlanningEngine(session)
      executor = ToolExecutor(budget, session_id)
      
      # 2. 加载项目记忆（P0新增，类似AGENTS.md/CLAUDE.md）
      project_memory = load_project_memory(play)  # 从Markdown文件加载
      
      # 3. 规划阶段（P0新增）
      if task_complexity > THRESHOLD:
          plan = planner.create_plan(goal, context)
          session_tree.append("plan", plan)  # 添加到会话树
      
      # 4. 执行循环
      for iteration in range(max_iterations):
          # 4.1 检查是否需要压缩（P0新增，学习Pi Agent）
          if context_tokens > context_window - reserve_tokens:
              compaction = compact_session(session_tree)
              session_tree.append("compaction", compaction)
          
          # 4.2 模型调用（使用活动分支历史）
          active_branch = session_tree.get_active_branch()
          resp = gateway.chat(
              messages=build_history(active_branch),
              project_memory=project_memory,  # 项目级记忆
              tools=tools
          )
          
          # 4.3 工具执行（带反思）
          for use in uses:
              result, is_error, meta = executor.run(ctx, name, input)
              session_tree.append("tool_result", result)  # 添加到会话树
              if is_error and should_reflect(meta):
                  reflection = reflect_on_failure(meta)
                  session_tree.append("reflection", reflection)
          
          # 4.4 计划更新（P0新增）
          if plan and plan.should_update(result):
              plan = planner.update_plan(plan, result)
              session_tree.append("plan_update", plan)
      
      # 5. 经验记录（P1新增）
      experience = extract_experience(session, outcome)
      skill_library.record(experience)
      
      # 6. 评估记录（P0新增）
      evaluation_metrics = evaluate_turn(session, outcome)
      evaluation_framework.record(evaluation_metrics)

## D1 记忆系统架构（P0）

**设计原则**：对齐Pi Agent和Claude Code，简单文件记忆 + 会话上下文，**不引入工作内存、任务历史数据库、实体关系存储、向量检索**

### D1.1 项目级记忆文件（Project Memory）

**类似AGENTS.md（Pi）和CLAUDE.md（Claude Code）**

    存储：Markdown文件
    位置：
      ├── play_memory.md（短剧级，类似项目级）
      └── ~/.shortplay/agent/global_memory.md（用户级，可选）
    
    内容示例：
    ```markdown
    # 短剧创作约定
    
    ## 用户偏好
    - 对白不超过20字
    - 悬疑风格，节奏要快
    - 每集结尾必须有反转
    
    ## 角色设定
    - 角色A：勇敢，目标复仇，与角色B敌对
    - 角色B：狡猾，反派
    - 角色C：角色A的ally
    
    ## 剧情线索
    - 第3集埋下伏笔：角色A发现线索
    - 第5集揭示真相
    ```

**用途**：存储创作约定、用户偏好、角色设定、剧情线索等持久化信息

**加载时机**：每次会话开始时自动加载到system prompt

**编辑方式**：
- 通过工具 `edit_project_memory` 编辑（agent调用）
- 通过API `GET/PUT /api/plays/{id}/memory/` 编辑（用户操作）

**与Pi Agent/Claude Code的对比**：
- Pi Agent: AGENTS.md（`~/.pi/agent/`、父目录、当前目录）
- Claude Code: CLAUDE.md（企业/用户/项目三级）
- 我们: play_memory.md（短剧级，存储在数据库或文件系统）

### D1.2 树状会话历史（Tree-structured Session）⭐

**学习Pi Agent的核心创新**

    存储：JSONL文件（JSON Lines）
    位置：media/sessions/{play_id}/{session_id}.jsonl
    结构：树状（每个条目有id和parent_id）
    活动分支：当前条目标识活动分支
    
    条目类型：
    - user_message
    - assistant_message
    - tool_call
    - tool_result
    - plan（计划）
    - plan_update（计划更新）
    - reflection（反思）
    - compaction（压缩摘要）
    - branch_summary（分支摘要）

**数据结构**：
```python
class SessionEntry:
    id: str  # UUID
    parent_id: str | None  # 父条目ID
    timestamp: datetime
    type: str  # 条目类型
    content: dict  # 条目内容
    metadata: dict  # 元数据（tokens、cost等）

class SessionTree:
    play_id: str
    session_id: str
    entries: list[SessionEntry]  # 所有条目
    active_entry_id: str  # 当前活动条目
```

**示例**：
```
entry:  0     1     2     3      4     5     6
      ┌─────┬─────┬─────┬──────┬─────┬─────┬──────┐
      │ usr │ ass │ tool │ usr │ ass │ tool │ ass │
      └─────┴─────┴─────┴──────┴─────┴─────┴──────┘
        │     │     │      │     │     │      │
        │     │     │      │     │     │      └─ 活动条目
        │     │     │      │     │     │
        │     │     │      │     │     └─ parent: 4
        │     │     │      │     │
        │     │     │      │     └─ parent: 3
        │     │     │      │
        │     │     │      └─ parent: 2（可从此处分支）
        │     │     │
        │     │     └─ parent: 1
        │     │
        │     └─ parent: 0
        │
        └─ parent: None（根节点）
```

**分支操作**：
```python
# 从entry 3创建分支
session_tree.create_branch(from_entry_id="3", new_content="修改后的用户消息")

# 效果：
# 原分支：0 → 1 → 2 → 3 → 4 → 5 → 6
# 新分支：0 → 1 → 2 → 3 → 7 → 8 → 9（新分支）
```

**导航命令**：
```python
# /tree - 浏览会话树
session_tree.navigate_to(entry_id="3")

# /fork - 从某个点创建新会话
session_tree.fork(entry_id="3", new_session_name="替代方案")

# /clone - 复制活动分支到新会话
session_tree.clone(new_session_name="副本")
```

**与Pi Agent的对比**：
- Pi Agent: JSONL文件，存储在`~/.pi/agent/sessions/`
- 我们: JSONL文件，存储在`media/sessions/{play_id}/`
- 相同：树状结构、分支支持、parent_id引用

### D1.3 上下文压缩（Compaction）⭐

**学习Pi Agent的压缩机制**

**触发条件**：
```python
context_tokens > context_window - reserve_tokens
# 默认reserve_tokens = 16384
# keep_recent_tokens = 20000（可配置）
```

**工作流程**：
```
1. 找切割点
   └── 从后往前遍历活动分支，累积token直到keep_recent_tokens

2. 提取消息
   └── 从上一个保留边界到切割点

3. 生成摘要
   └── 调用LLM生成结构化摘要
   └── 传递上一个摘要作为迭代上下文（如果有）

4. 追加条目
   └── 保存CompactionEntry到会话树

5. 重建上下文
   └── 使用summary + first_kept_entry_id之后的消息
```

**图示**：
```
压缩前：
entry:  0     1     2     3      4     5     6      7      8     9
      ┌─────┬─────┬─────┬──────┬─────┬─────┬──────┬──────┬─────┬─────┐
      │ usr │ ass │ tool │ usr │ ass │ tool │ tool │ ass │ tool│
      └─────┴─────┴─────┴──────┴─────┴─────┴──────┴──────┴─────┴─────┘
              └────────┬───────┘ └──────────────┬──────────────┘
             messages_to_summarize            kept messages
                                 ↑
                        first_kept_entry_id (entry 4)

压缩后：
entry:  0     1     2     3      4     5     6      7      8     9     10
      ┌─────┬─────┬─────┬──────┬─────┬─────┬──────┬──────┬─────┬─────┬─────┐
      │ usr │ ass │ tool │ usr │ ass │ tool │ tool │ ass │ tool│ cmp │
      └─────┴─────┴─────┴──────┴─────┴─────┴──────┴──────┴─────┴─────┴─────┘
             └──────────┬──────┘ └──────────────────────┬───────────────────┘
               not sent to LLM                    sent to LLM
                                                       ↑
                                            starts from first_kept_entry_id
```

**CompactionEntry结构**：
```python
class CompactionEntry(SessionEntry):
    type: str = "compaction"
    summary: str  # LLM生成的摘要
    first_kept_entry_id: str  # 保留的第一个条目ID
    tokens_before: int  # 压缩前的token数
    details: dict  # 额外信息（read_files、modified_files等）
```

**关键特性**：
- 原始条目**保留在会话树中**（不删除）
- 压缩只影响**发送给LLM的内容**
- 支持手动触发：`/compact [instructions]`
- 支持自定义策略（通过extension）

**可配置项**：
```python
COMPACTION_CONFIG = {
    "reserve_tokens": 16384,  # 保留空间
    "keep_recent_tokens": 20000,  # 保留最近消息
    "auto_compact": True,  # 自动压缩
    "summary_model": "claude-3-haiku",  # 摘要模型（可用小模型）
}
```

**与Pi Agent的对比**：
- Pi Agent: 默认reserve 16384, keep 20k
- 我们: 相同的默认值，但可按短剧配置
- 相同：树状结构中保留原始条目

### D1.4 分支摘要（Branch Summarization）⭐

**学习Pi Agent的分支摘要机制**

**触发时机**：从分支A切换到分支B时

**目的**：保留被放弃分支的相关工作，不丢失上下文

**工作流程**：
```
1. 检测到分支切换（/tree导航）
2. 摘要被离开的分支（分支A）
3. 将摘要附加到进入的分支（分支B）
4. 保留被放弃分支的相关工作
5. 不包含每一条消息
```

**BranchSummaryEntry结构**：
```python
class BranchSummaryEntry(SessionEntry):
    type: str = "branch_summary"
    summarized_branch_id: str  # 被摘要的分支ID
    summary: str  # 分支摘要
    cumulative_files: dict  # 累积的文件操作
    # - read_files: list[str]
    # - modified_files: list[str]
```

**示例**：
```
分支A（被放弃）：
  - 用户要求修改第3集节奏
  - Agent分析了节奏问题
  - 提出了3个修改方案
  - 用户选择了方案2

分支B（进入）：
  + BranchSummary: "用户要求修改第3集节奏，已分析问题，选择方案2（增加反转）"
  - 继续执行方案2
```

**与Pi Agent的对比**：
- Pi Agent: 切换分支时自动摘要
- 我们: 相同的机制
- 相同：保留被放弃分支的工作

### D1.5 Skills机制（按需加载）⭐

**学习Pi Agent的Skills机制**

**定义**：能力包，包含指令和工具

**存储**：
```
media/skills/
├── pacing_analysis/
│   ├── skill.md（指令）
│   └── tools.py（工具）
├── dialogue_polish/
│   ├── skill.md
│   └── tools.py
└── suspense_techniques/
    ├── skill.md
    └── tools.py
```

**加载策略**：
```
1. 启动时：只加载技能描述（name + brief description）
2. 使用时：加载完整指令和工具（on-demand）
3. 好处：Progressive disclosure without busting the prompt cache
```

**示例**：
```python
# 启动时加载到system prompt
skills = [
    {"name": "pacing_analysis", "description": "分析剧本节奏"},
    {"name": "dialogue_polish", "description": "润色对白"},
    {"name": "suspense_techniques", "description": "悬疑技巧"},
]

# 使用时加载完整内容
if user_request_mentions("节奏"):
    skill = load_skill("pacing_analysis")
    # skill.instructions + skill.tools 加载到上下文
```

**与Pi Agent的对比**：
- Pi Agent: Skills按需加载
- 我们: 相同的机制
- 相同：Progressive disclosure

### D1.6 与Pi Agent/Claude Code的对比总结

| 特性 | Claude Code | Pi Agent | 我们的设计 |
|------|-------------|----------|-----------|
| **项目指令文件** | ✅ CLAUDE.md | ✅ AGENTS.md | ✅ play_memory.md |
| **会话存储** | 线性 | ✅ 树状结构 | ✅ 树状结构 |
| **会话分支** | ❌ | ✅ | ✅ |
| **上下文压缩** | 自动 | ✅ 自动+可自定义 | ✅ 自动+可自定义 |
| **分支摘要** | ❌ | ✅ | ✅ |
| **Skills** | ❌ | ✅ 按需加载 | ✅ 按需加载 |
| **Extensions** | 有限 | ✅ 极强 | 中等（后续扩展） |
| **工作内存** | ❌ | ❌ | ❌ 已移除 |
| **任务历史** | ❌ | ❌ | ❌ 已移除 |
| **实体关系** | ❌ | ❌ | ❌ 已移除 |
| **向量检索** | ❌ | ❌（可构建） | ❌ 已移除 |

**结论**：我们的设计与Pi Agent高度对齐，比Claude Code更先进（有树状会话和分支摘要）

## D2 规划引擎（P0）

### D2.1 Plan-and-Solve模式

    Plan
      session FK
      goal text
      steps JSON  # [{"id": 1, "description": "...", "status": "PENDING"}]
      status: ACTIVE | COMPLETED | FAILED | ABANDONED
      created_at, updated_at

**规划流程**：

    def create_plan(goal, context):
        prompt = f"""
        目标：{goal}
        上下文：{context}
        
        请将目标分解为3-7个可执行的子任务，每个子任务应该：
        1. 明确具体，可独立执行
        2. 有清晰的完成标准
        3. 考虑依赖关系
        
        输出格式：
        [
          {{"id": 1, "description": "...", "depends_on": []}},
          {{"id": 2, "description": "...", "depends_on": [1]}},
          ...
        ]
        """
        response = gateway.chat(messages=[{"role": "user", "content": prompt}])
        return parse_plan(response)

### D2.2 Reflexion反思机制

    Reflection
      session FK
      turn_id int
      failure_context JSON
      root_cause text
      lessons_learned text
      strategy_adjustment JSON
      created_at

**反思触发条件**：
- 工具调用失败次数 >= 2
- 任务执行超时
- 用户明确反馈不满意

**反思流程**：

    def reflect_on_failure(failure_context, session_tree):
        prompt = f"""
        任务执行失败：
        {failure_context}
        
        请分析：
        1. 失败的根本原因是什么？
        2. 可以学到什么教训？
        3. 下次应该如何调整策略？
        
        输出格式：
        {{
          "root_cause": "...",
          "lessons_learned": "...",
          "strategy_adjustment": {{"key": "value"}}
        }}
        """
        response = gateway.chat(messages=[{"role": "user", "content": prompt}])
        reflection = parse_reflection(response)
        
        # 记录反思到会话树
        session_tree.append("reflection", reflection)
        
        return reflection

### D2.3 动态规划更新

    def should_update_plan(plan, result):
        # 计划完成度
        completed_steps = sum(1 for s in plan.steps if s["status"] == "COMPLETED")
        completion_rate = completed_steps / len(plan.steps)
        
        # 触发更新的条件
        return (
            completion_rate > 0.5 or  # 完成过半
            result.get("unexpected_outcome") or  # 意外结果
            result.get("blocked")  # 被阻塞
        )
    
    def update_plan(plan, result):
        prompt = f"""
        原计划：{plan.steps}
        执行结果：{result}
        
        请根据执行结果调整计划：
        - 已完成的步骤标记为COMPLETED
        - 根据新信息调整未执行的步骤
        - 如有必要，添加新步骤
        
        输出调整后的完整计划。
        """
        response = gateway.chat(messages=[{"role": "user", "content": prompt}])
        updated_plan = parse_plan(response)
        
        # 记录计划变更历史
        PlanRevision.objects.create(
            plan=plan,
            revision=plan.steps,
            reason=result.get("summary")
        )
        
        return updated_plan

## D3 评估框架（P0）

### D3.1 评估指标模型

    EvaluationMetric
      session FK
      turn_id int
      metric_name varchar(100)  # task_completion | user_satisfaction | cost | latency
      metric_value float
      metadata JSON
      created_at
      
    索引：(session, metric_name), (metric_name, created_at)

### D3.2 评估维度

**任务完成率**：
```python
def evaluate_task_completion(session):
    total_tasks = TaskRecord.objects.filter(
        input_summary__session_id=session.pk
    ).count()
    
    completed_tasks = TaskRecord.objects.filter(
        input_summary__session_id=session.pk,
        status=TaskStatus.SUCCESS
    ).count()
    
    return completed_tasks / total_tasks if total_tasks > 0 else 0
```

**用户满意度**：
```python
def evaluate_user_satisfaction(session):
    total_proposals = AssistantProposal.objects.filter(
        session=session
    ).count()
    
    accepted_proposals = AssistantProposal.objects.filter(
        session=session,
        status=ProposalStatus.APPLIED
    ).count()
    
    return accepted_proposals / total_proposals if total_proposals > 0 else 0
```

**成本效率**：
```python
def evaluate_cost_efficiency(session):
    total_cost = session_cost(session)
    total_tasks = TaskRecord.objects.filter(
        input_summary__session_id=session.pk,
        status=TaskStatus.SUCCESS
    ).count()
    
    return total_cost / total_tasks if total_tasks > 0 else 0
```

### D3.3 评估看板

    GET /api/assistant/evaluation/?play=&period=7d
    
    Response:
    {
      "task_completion_rate": 0.85,
      "user_satisfaction": 0.90,
      "avg_cost_per_task": 0.45,
      "avg_latency_ms": 3500,
      "tool_success_rate": 0.92,
      "trend": {
        "task_completion_rate": [0.80, 0.82, 0.85, ...],
        "user_satisfaction": [0.88, 0.89, 0.90, ...]
      }
    }

## D4 多Agent协作（P1）

### D4.1 Agent角色定义

    AgentRole
      name varchar(100)  # writer | critic | director | coordinator
      description text
      system_prompt text
      tools JSON  # 允许使用的工具列表
      model_config FK(AgentConfig)
      is_active boolean
      
    预置角色：
    - writer: 负责剧本创作，使用 get_* 和 propose_*_edit 工具
    - critic: 负责审稿，使用 get_* 和 review_* 工具
    - director: 负责镜头设计，使用 get_* 和 propose_shot_edit 工具
    - coordinator: 负责协调，可调用其他Agent

### D4.2 Agent通信机制

    AgentCommunication
      session FK
      from_agent varchar(100)
      to_agent varchar(100)
      message_type varchar(50)  # TASK | RESULT | FEEDBACK | COORDINATION
      content JSON
      created_at
      
    索引：(session, to_agent, created_at)

**通信协议**：

    # 协调者分配任务
    {
      "type": "TASK",
      "from": "coordinator",
      "to": "writer",
      "content": {
        "task": "创作第3集大纲",
        "context": {...},
        "deadline": "2026-11-11T12:00:00Z"
      }
    }
    
    # 编剧返回结果
    {
      "type": "RESULT",
      "from": "writer",
      "to": "coordinator",
      "content": {
        "status": "SUCCESS",
        "output": {...},
        "confidence": 0.85
      }
    }
    
    # 审稿者提供反馈
    {
      "type": "FEEDBACK",
      "from": "critic",
      "to": "writer",
      "content": {
        "score": 7.5,
        "issues": ["节奏偏慢", "冲突不够强烈"],
        "suggestions": ["增加一个反转", "缩短铺垫"]
      }
    }

### D4.3 协作流程

    def coordinate_multi_agent_task(goal, session):
        coordinator = Agent(role="coordinator", session=session)
        
        # 1. 任务分解
        subtasks = coordinator.decompose_task(goal)
        
        # 2. 分配任务
        results = []
        for subtask in subtasks:
            agent = select_agent_for_task(subtask)
            result = agent.execute(subtask)
            results.append(result)
            
            # 3. 质量检查
            if needs_review(subtask):
                critic = Agent(role="critic", session=session)
                feedback = critic.review(result)
                
                # 4. 根据反馈修改
                if feedback.score < THRESHOLD:
                    result = agent.revise(result, feedback)
        
        # 5. 整合结果
        final_output = coordinator.integrate_results(results)
        return final_output

### D4.4 竞争机制

    def competitive_generation(task, session):
        # 多个Agent并行生成方案
        agents = [Agent(role=r, session=session) for r in ["writer_v1", "writer_v2"]]
        
        # 并行执行
        proposals = parallel_execute([a.generate(task) for a in agents])
        
        # 评估打分
        critic = Agent(role="critic", session=session)
        scores = [critic.evaluate(p) for p in proposals]
        
        # 选择最佳方案
        best_proposal = max(zip(proposals, scores), key=lambda x: x[1])
        return best_proposal

## D5 经验学习机制（P1）

### D5.1 技能库

    SkillLibrary
      play FK（null表示全局技能）
      skill_name varchar(200)
      skill_type varchar(50)  # STRATEGY | TEMPLATE | PATTERN
      description text
      trigger_conditions JSON  # {"task_keywords": ["节奏", "pacing"], "target": "episode_script"}
      execution_steps JSON
      success_count int
      failure_count int
      created_at, updated_at
      
    索引：(play, skill_type), (success_count DESC)
    
    # 检索方式：按trigger_conditions.task_keywords进行关键词匹配（Django ORM contains查询）

**技能示例**：
```python
{
  "skill_name": "修改剧本节奏的成功经验",
  "skill_type": "STRATEGY",
  "trigger_conditions": {
    "task_keywords": ["节奏", "pacing"],
    "target": "episode_script"
  },
  "execution_steps": [
    "1. 读取当前剧本",
    "2. 识别节奏问题（铺垫过长、冲突不足）",
    "3. 提出增加反转或缩短铺垫的修改",
    "4. 生成提案并等待用户确认"
  ],
  "success_count": 15,
  "failure_count": 3
}
```

### D5.2 经验提取

    def extract_experience(session, outcome):
        # 提取任务特征
        task_features = {
            "goal": session.goal,
            "tools_used": [t.name for t in session.tool_calls],
            "iterations": session.iteration_count,
            "success": outcome == "success"
        }
        
        # 提取经验教训
        if outcome == "success":
            lessons = "成功策略：..."
        else:
            lessons = "失败原因：...，改进方向：..."
        
        # 记录到会话树（替代TaskHistory）
        session_tree.append("experience", {
            "task_description": session.goal,
            "task_type": "SCRIPT_EDIT",
            "context": task_features,
            "outcome": outcome,
            "success": (outcome == "success"),
            "lessons_learned": lessons
        })
        
        # 更新技能库
        if outcome == "success":
            update_skill_library(session)

### D5.3 策略优化

    def optimize_strategy(session):
        # 从会话历史中查询成功经验（替代TaskHistory）
        # 遍历会话树中的experience条目
        experiences = session_tree.find_entries(
            type="experience",
            filters={"success": True}
        )
        
        # 或从技能库中检索相关技能
        related_skills = skill_library.search(
            keyword="节奏",
            limit=5
        )
        
        # 统计成功策略
        success_strategies = [
            exp.content.get("strategy") 
            for exp in experiences 
            if exp.content.get("success")
        ]
        
        # 选择最佳策略
        best_strategy = most_frequent(success_strategies)
        
        return best_strategy

## D6 多模态能力（P1）

### D6.1 视觉理解服务

    VisionUnderstandingService
      - analyze_image(image_url, context) -> analysis
      - compare_with_script(image_analysis, script_context) -> consistency_score
      - suggest_improvements(image_analysis, script_context) -> suggestions

**实现方案**：
- 使用GPT-4V或Claude Vision API
- 输入：图片URL + 剧本上下文
- 输出：图片内容分析、与剧本的一致性评分、改进建议

**示例**：
```python
analysis = vision_service.analyze_image(
    image_url="https://...",
    context={
        "scene_description": "夜晚，角色A在雨中站立",
        "mood": "忧郁",
        "lighting": "低对比度"
    }
)

# 返回：
{
  "content": "一个男性角色站在雨中，背景是城市夜景",
  "consistency_score": 0.85,
  "issues": ["光线对比度过高，不符合'低对比度'要求"],
  "suggestions": ["降低对比度", "增加雨滴效果"]
}
```

### D6.2 视觉反馈循环

    def generate_image_with_feedback(shot, script_context):
        # 1. 生成图片
        image = gateway.call("IMAGE", prompt=shot.visual_prompt)
        
        # 2. 分析图片
        analysis = vision_service.analyze_image(image.url, script_context)
        
        # 3. 检查一致性
        if analysis.consistency_score < 0.8:
            # 4. 调整Prompt
            improved_prompt = improve_prompt(
                shot.visual_prompt, 
                analysis.suggestions
            )
            
            # 5. 重新生成（最多重试3次）
            return generate_image_with_feedback(
                shot, 
                script_context, 
                improved_prompt,
                retry_count=1
            )
        
        return image

## D7 工具生态（P2）

### D7.1 工具注册表

    ToolRegistry
      tool_name varchar(100) UNIQUE
      tool_type varchar(50)  # BUILTIN | COMMUNITY | CUSTOM
      category varchar(50)  # READ | WRITE | EXTERNAL | COMPUTE
      description text
      input_schema JSON
      output_schema JSON
      handler_code text  # Python代码或引用
      author FK(User)
      install_count int
      rating float
      is_verified boolean
      created_at, updated_at

### D7.2 工具市场API

    GET /api/assistant/tools/marketplace/?category=&rating=
    POST /api/assistant/tools/marketplace/{id}/install/
    POST /api/assistant/tools/custom/  # 创建自定义工具

### D7.3 工具链式调用

    def chain_tools(tool_chain, input_data):
        result = input_data
        for tool_name in tool_chain:
            tool = get_tool(tool_name)
            result = tool.execute(result)
        return result
    
    # 示例：搜索参考资料 → 提取关键信息 → 生成摘要
    chain = ["web_search", "extract_key_info", "generate_summary"]
    result = chain_tools(chain, {"query": "短剧剧本创作技巧"})

## D8 实时协作（P2）

### D8.1 WebSocket通信

    # 需要升级到ASGI + Django Channels
    
    Consumer: AssistantConsumer
      - connect(): 建立WebSocket连接
      - receive(): 接收用户实时指令
      - send_agent_event(): 推送Agent执行事件
      - interrupt(): 用户中断Agent执行

### D8.2 渐进自主

    TrustLevel
      user FK
      trust_score float  # 0.0 - 1.0
      auto_approve_threshold float  # 超过此分数自动批准
      
    def should_auto_approve(user, proposal):
        trust = TrustLevel.objects.get(user=user)
        confidence = proposal.confidence_score
        return (
            trust.trust_score > trust.auto_approve_threshold
            and confidence > 0.9
        )

## D9 成本优化（P2）

### D9.1 动态模型选择

    def select_model_for_task(task_complexity, agent_config):
        # 简单任务：小模型
        if task_complexity < 0.3:
            return agent_config.small_model or default_small_model
        
        # 中等任务：中模型
        elif task_complexity < 0.7:
            return agent_config.medium_model or default_medium_model
        
        # 复杂任务：大模型
        else:
            return agent_config.llm_model  # 主模型

**任务复杂度评估**：
```python
def estimate_task_complexity(task_description, context):
    factors = {
        "length": len(task_description),
        "tools_needed": count_tools_needed(task_description),
        "reasoning_depth": estimate_reasoning_depth(task_description),
        "context_size": len(str(context))
    }
    
    # 加权计算
    complexity = (
        factors["length"] / 1000 * 0.2 +
        factors["tools_needed"] / 10 * 0.3 +
        factors["reasoning_depth"] / 5 * 0.3 +
        factors["context_size"] / 10000 * 0.2
    )
    
    return min(complexity, 1.0)
```

### D9.2 智能缓存

    SmartCache
      cache_key varchar(500) UNIQUE
      cache_value JSON
      ttl int
      hit_count int
      created_at
      
    索引：(cache_key), (hit_count DESC)

**缓存策略**：
```python
def get_or_generate(cache_key, generator_func, ttl=3600):
    # 1. 精确匹配
    cached = SmartCache.objects.filter(cache_key=cache_key).first()
    if cached and not expired(cached):
        cached.hit_count += 1
        cached.save()
        return cached.cache_value
    
    # 2. 相似匹配（语义缓存）
    similar = SmartCache.objects.filter(
        cache_key__similar=cache_key,
        created_at__gte=now() - timedelta(hours=24)
    ).order_by_similarity(embed(cache_key), limit=1).first()
    
    if similar and similar.similarity_score > 0.95:
        return similar.cache_value
    
    # 3. 生成新结果
    result = generator_func()
    SmartCache.objects.create(
        cache_key=cache_key,
        cache_value=result,
        ttl=ttl
    )
    return result
```

### D9.3 成本预测

    CostPrediction
      session FK
      predicted_cost decimal
      actual_cost decimal
      confidence float
      factors JSON
      created_at

**预测模型**：
```python
def predict_task_cost(task_description, context, historical_data):
    features = extract_features(task_description, context)
    
    # 基于历史数据的简单线性回归
    model = train_cost_model(historical_data)
    predicted_cost = model.predict(features)
    
    return {
        "predicted_cost": predicted_cost,
        "confidence": model.confidence_score,
        "factors": features
    }

def should_terminate_early(current_cost, predicted_cost, budget):
    return (current_cost + predicted_cost) > budget * 0.9
```

## D10 上下文管理优化（P2）

### D10.1 智能压缩

    def compress_context(messages, max_tokens):
        # 1. 重要性评分
        scored_messages = [
            {
                "message": msg,
                "importance": score_importance(msg, current_task)
            }
            for msg in messages
        ]
        
        # 2. 按重要性排序
        scored_messages.sort(key=lambda x: x["importance"], reverse=True)
        
        # 3. 保留最重要的消息，直到token预算用尽
        kept_messages = []
        total_tokens = 0
        for item in scored_messages:
            msg_tokens = count_tokens(item["message"])
            if total_tokens + msg_tokens <= max_tokens:
                kept_messages.append(item["message"])
                total_tokens += msg_tokens
        
        # 4. 按原始顺序返回
        kept_messages.sort(key=lambda m: m["index"])
        return kept_messages

**重要性评分**：
```python
def score_importance(message, current_task):
    score = 0.0
    
    # 用户消息重要性高
    if message["role"] == "user":
        score += 0.5
    
    # 包含关键决策的消息
    if contains_decision(message):
        score += 0.3
    
    # 与当前任务相关的消息
    relevance = compute_relevance(message, current_task)
    score += relevance * 0.2
    
    return score
```

### D10.2 分层检索

    L1 (Working Memory): 当前任务的临时状态
    L2 (Session Memory): 当前会话的历史
    L3 (Play Memory): 当前短剧的所有会话历史
    L4 (Global Memory): 跨短剧的全局经验
    
    def retrieve_context(query, session):
        # L1: 会话树活动分支（替代working_memory）
        l1_context = session_tree.get_active_branch_messages()
        
        # L2: 当前会话相关消息
        l2_context = search_session_messages(session, query, limit=5)
        
        # L3: 短剧相关经验（从project_memory.md）
        l3_context = load_project_memory(session.play, query, limit=3)
        
        # L4: 全局经验（仅复杂任务）
        if task_complexity > 0.7:
            l4_context = search_global_memories(query, limit=2)
        else:
            l4_context = []
        
        return {
            "L1": l1_context,
            "L2": l2_context,
            "L3": l3_context,
            "L4": l4_context
        }

## Risks

### R1 性能风险

- **会话树查询延迟**：大量条目时查询可能增加10-50ms延迟
  - **缓解**：使用索引、缓存活动分支、限制树深度
  
- **多Agent成本**：2-3x成本增加
  - **缓解**：仅复杂任务启用、设置成本上限

### R2 质量风险

- **记忆污染**：错误的记忆影响后续决策
  - **缓解**：记忆置信度评分、定期清理低质量记忆
  
- **过度规划**：简单任务也规划，增加延迟
  - **缓解**：任务复杂度阈值，简单任务跳过规划

### R3 安全风险

- **记忆注入**：恶意内容被存入记忆
  - **缓解**：记忆内容审查、用户确认机制
  
- **工具市场风险**：社区工具包含恶意代码
  - **缓解**：工具代码审查、沙箱执行、权限隔离

### R4 复杂度风险

- **系统复杂度**：10个新能力增加维护成本
  - **缓解**：模块化设计、逐步上线、充分测试

- **用户认知负担**：功能过多导致用户困惑
  - **缓解**：渐进式启用、智能默认值、良好文档

## Dependencies

### P0依赖

- 无新增依赖（使用Django ORM + SQLite/PostgreSQL普通查询）
- Redis（已有）

### P1依赖

- OpenAI/Anthropic视觉API
- networkx（实体图谱，可选，用于可视化）
- Celery（已有）

### P2依赖

- WebSocket支持（需升级ASGI）
- 工具沙箱执行环境

## Migration Strategy

1. **数据库迁移**：新增模型不修改现有表，向后兼容
2. **功能开关**：每个能力独立开关，可灰度发布
3. **数据迁移**：现有记忆数据自动升级到新格式
4. **回滚方案**：每个Phase独立可回滚

## Testing Strategy

### 单元测试

- 记忆系统：项目记忆文件读写、会话树操作（分支、导航）
- 规划引擎：任务分解、计划更新、反思生成
- 评估框架：指标计算、看板API
- 会话压缩：自动触发、手动触发、摘要生成、条目保留

### 集成测试

- 端到端流程：规划→执行→评估
- 多Agent协作：协调者→专家→审稿者
- 会话分支：创建分支→切换分支→分支摘要
- 上下文压缩：接近限制→自动压缩→重建上下文

### 性能测试

- 会话树查询延迟：<50ms（活动分支）
- 压缩延迟：<3秒（LLM调用）
- 记忆存储吞吐：>1000 ops/s
- 多Agent并发：10个Agent同时执行

### 安全测试

- Prompt注入防御：恶意输入不污染记忆
- 权限隔离：跨短剧数据不可访问
- 工具沙箱：恶意工具无法逃逸
