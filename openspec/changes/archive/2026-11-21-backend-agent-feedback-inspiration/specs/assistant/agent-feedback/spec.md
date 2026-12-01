# assistant/agent-feedback Specification Delta

## ADDED Requirements

### Requirement: 用户反馈实体与提交

系统 SHALL 提供会话级 Agent 反馈实体：所属会话、用户、协作轮次引用、1-5 星评分与可选评论；同一用户对同一轮次的重复提交 SHALL 覆盖既有反馈。提交端点 SHALL 仅接受会话属主；轮次缺省时 SHALL 定位该会话最近一个协作轮次。反馈 SHALL NOT 进入项目导出。

#### Scenario: 提交轮次反馈

- **WHEN** 会话属主对最近协作轮提交 2 星与评论
- **THEN** 反馈入库且可重复提交覆盖

#### Scenario: 非属主拒绝

- **WHEN** 非会话属主提交反馈
- **THEN** 返回 404（会话按属主隔离，与既有会话端点一致），无任何写入

#### Scenario: 无协作轮次

- **WHEN** 会话从未产生协作轮次时提交反馈（不带轮次参数）
- **THEN** 返回 404 指明无可反馈的协作轮

### Requirement: 反馈注入后续轮次

会话后续轮次的系统提示 SHALL 包含近期低分反馈摘要段（评分与评论原文，确定性拼接）；无低分反馈时该段 SHALL 为空且系统提示与无本能力时一致。反馈摘要 SHALL 仅来自本会话的反馈。

#### Scenario: 低分反馈注入

- **WHEN** 用户提交 2 星反馈后开启新轮次
- **THEN** 系统提示包含该反馈的评分与评论

#### Scenario: 无反馈零变化

- **WHEN** 会话无任何低分反馈时开启新轮次
- **THEN** 系统提示与建设前逐字节一致
