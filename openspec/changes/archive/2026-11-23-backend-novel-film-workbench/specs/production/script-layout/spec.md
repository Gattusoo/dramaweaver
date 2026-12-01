# production/script-layout Specification Delta

## ADDED Requirements

### Requirement: 剧本五要素结构化排版

系统 SHALL 对既有剧集数据（Episode/Scene/Shot/对白）渲染专业剧本排版：场次标题、角色、对话、动作指示、转场五要素，排版格式 SHALL 遵循 Fountain 语法规则。排版为只读渲染，SHALL NOT 引入新的编辑态（内容修改仍走既有 redo/提案链路）。

#### Scenario: Fountain 渲染

- **WHEN** 对一集请求剧本排版
- **THEN** 输出符合 Fountain 语法的五要素文本，场景标题/角色名/对话/动作/转场各按规则格式化

### Requirement: 排版导出

系统 SHALL 支持导出格式：fountain（纯文本）、txt、pdf。导出 SHALL 要求剧内读权限；导出文件流 SHALL 复用既有文件服务（不新建存储）。历史 ScriptVersion 对应的排版 SHALL 可按版本导出。

#### Scenario: 按版本导出

- **WHEN** 对历史剧本版本请求 pdf 导出
- **THEN** 按该版本数据渲染导出，而非当前版本
