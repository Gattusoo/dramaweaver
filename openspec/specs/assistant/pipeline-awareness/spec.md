# assistant/pipeline-awareness Specification

## Purpose
让助手在对话循环内感知流水线状态并给出下一步建议：两个只读工具按剧隔离地聚合短剧状态、分集进度、待审核项与进行中任务，建议规则与既有状态机一致且不自动执行任何操作。

## Requirements

### Requirement: 流水线状态查询

系统 SHALL 提供只读工具 `pipeline_status`：返回当前短剧状态（含中文语义标签）、各分集状态与素材就绪度、待审核项（暂停态标记与待审核资产计数）、进行中任务按类型计数。工具 SHALL 按当前会话所属短剧隔离，SHALL NOT 读取其他短剧的数据。工具 SHALL 为纯只读（不重算聚合状态、不写任何字段、不产生事件）。存在需人工确认恢复的任务时，返回 SHALL 包含显式的恢复提示字段。

#### Scenario: 暂停态查询

- **WHEN** 短剧处于剧本审核暂停态，agent 调用 pipeline_status
- **THEN** 返回含暂停态标记、待审核资产计数与各分集进度，且不改变任何状态

#### Scenario: 按剧隔离

- **WHEN** 会话 A（短剧甲）调用 pipeline_status，另一短剧乙存在进行中任务
- **THEN** 返回只含短剧甲的任务计数，不含乙的任何数据

#### Scenario: 等待人工恢复

- **WHEN** 短剧存在状态为需人工确认恢复的任务记录
- **THEN** 返回包含恢复提示，不把该任务计入普通进行中计数

### Requirement: 下一步建议

系统 SHALL 提供只读工具 `pipeline_next_steps`：基于状态机合法转换语义返回下一步建议列表，每条建议 SHALL 标明当前状态来源，暂停态建议 SHALL 包含待审核信息，建议 SHALL 为描述性文本且系统 SHALL NOT 因该工具自动执行任何流程操作。未知状态 SHALL 返回无建议的显式说明而非报错。两工具调用 SHALL 计入既有工具调用预算。

#### Scenario: 暂停态建议

- **WHEN** 短剧处于素材审核暂停态且存在待审核资产，agent 调用 pipeline_next_steps
- **THEN** 返回建议说明审核通过后进入合成，并附待审核计数信息

#### Scenario: 终态建议

- **WHEN** 短剧已完成，agent 调用 pipeline_next_steps
- **THEN** 返回完成态的建议（如可发布或重做），不报错

#### Scenario: 不自动执行

- **WHEN** agent 调用 pipeline_next_steps
- **THEN** 短剧状态、任务、资产均不发生任何变化，返回仅为文本建议
