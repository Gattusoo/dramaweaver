# assistant/llm-output-parsing Specification

## Purpose
定义从模型输出中提取结构化数据的健壮性要求：模型响应是付费产物，只要其中存在合法 JSON 就应被取出使用，不得因前后说明文字、围栏或示例中的括号而丢弃；提取失败必须降级而不是让调用方崩溃。

## Requirements

### Requirement: 结构化输出提取

系统 SHALL 从模型响应文本中提取结构化 JSON，且提取 SHALL 在以下情形下仍然成功：JSON 前后存在说明性文字；JSON 被 Markdown 代码围栏包裹；说明文字或后续示例中包含括号字符（`{}`、`[]`）；JSON 对象内嵌同类嵌套结构。系统 SHALL NOT 采用"贪婪匹配到文本中最后一个括号"的方式确定 JSON 边界。提取成功时 SHALL 返回解析后的值；提取失败（文本中确无合法 JSON）SHALL 返回空结果供调用方降级，SHALL NOT 抛出未捕获异常。

#### Scenario: JSON 后跟含括号的说明

- **WHEN** 模型返回 `{"a": 1}` 后跟"说明：用 {大括号} 表示集合"
- **THEN** 系统成功提取 `{"a": 1}`，不因尾部括号而解析失败

#### Scenario: JSON 后跟示例代码块

- **WHEN** 模型返回一个 JSON 对象，随后又给出一个 ```json 示例块
- **THEN** 系统提取首个合法 JSON 对象并返回

#### Scenario: 前缀文字含方括号

- **WHEN** 模型返回 `prefix [note] {"a":1}`
- **THEN** 系统提取 `{"a": 1}`

#### Scenario: 文本中确无 JSON

- **WHEN** 模型返回纯散文，不含任何合法 JSON
- **THEN** 提取返回空结果，调用方据此降级，不抛异常

### Requirement: 提取失败的降级一致性

所有依赖结构化输出的能力（计划分解、反思、审查、经验提取、分支摘要等）SHALL 在提取失败时走各自既有的降级路径，SHALL NOT 因提取实现差异而出现"某些调用点降级、另一些调用点抛异常"。降级 SHALL 被记录，使付费但未被利用的输出可被观察。

#### Scenario: 计划分解提取失败

- **WHEN** 规划器的输出无法提取出 JSON 数组
- **THEN** 系统使用启发式步骤创建计划，轮次正常继续

#### Scenario: 审查输出提取失败

- **WHEN** 审查模型的输出无法提取出 JSON 对象
- **THEN** 系统返回可辨识的降级结果，接口不返回 5xx
