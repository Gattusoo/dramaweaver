# assistant/multi-agent Specification Delta

## MODIFIED Requirements

### Requirement: 协作编排

协调者 SHALL 对复杂目标执行"分解 → 分配 → 审稿 → 整合"流程：编剧产出初稿，审稿角色按剧情逻辑/对白质量/节奏/吸引力打分并给出改进建议（分数与建议以 FEEDBACK 记录），导演角色整合为最终交付文本。任一角色不可用或 LLM 调用失败时，流程 SHALL 降级继续而非整轮失败。

竞争择优时系统 SHALL 生成结构化决策解释（选中候选索引/风格/总分/各候选对比/择优依据文案），SHALL 随协作结果与协调者事件披露，并 SHALL 指示整合角色在交付中说明方案选择理由。决策解释 SHALL 从既有打分数据确定性生成，SHALL NOT 额外调用模型；全部候选无有效打分时 SHALL 以兜底文案说明。非竞争模式 SHALL NOT 生成决策解释。

#### Scenario: 三角色协作完成

- **WHEN** 用户 POST /api/assistant/sessions/{id}/collaborate/ 提交创作目标
- **THEN** 返回 202 与 `task_record_id`
- **AND** 轮次完成后产生 TASK/RESULT/FEEDBACK/COORDINATION 四类通信记录
- **AND** 会话中新增一条 assistant 消息，内容为导演整合后的最终文本

#### Scenario: 审稿失败降级

- **WHEN** 审稿角色的 LLM 调用抛错
- **THEN** 协作继续使用编剧初稿交给导演整合
- **AND** 轮次最终状态为 SUCCESS

#### Scenario: 择优决策解释

- **WHEN** 竞争模式完成择优且候选有有效打分
- **THEN** 协作结果携带结构化决策解释（选中索引/风格/分数/候选对比/依据文案），整合角色的任务包含说明选择理由的指令

#### Scenario: 无打分的兜底

- **WHEN** 竞争模式审稿未产出任何有效分数
- **THEN** 决策解释以兜底文案说明取首个有产出的候选，不抛错

#### Scenario: 非竞争无解释

- **WHEN** 协作以非竞争模式执行
- **THEN** 协作结果的决策解释字段为空
