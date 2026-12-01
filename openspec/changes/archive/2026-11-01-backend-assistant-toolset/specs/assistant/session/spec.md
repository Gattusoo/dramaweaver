# Spec Delta

## MODIFIED Requirements

### Requirement: 工具隔离

工具 SHALL 只能访问会话所属短剧的数据，SHALL 忽略模型传入的 play 标识。工具入参 SHALL 经过 JSON schema 校验。资产文本 SHALL 只出现在 tool_result 中，不拼入 system prompt。素材库检索 SHALL 只返回公共素材与会话用户自己的私有素材。引用角色等关联对象时，SHALL 只接受本剧内的对象。

#### Scenario: 跨剧访问

- **WHEN** 模型调用 get_scene，传入的是另一部短剧的 scene_id
- **THEN** 工具返回"未找到"错误，不泄露数据

#### Scenario: 引用其他短剧的角色

- **WHEN** 模型调用 propose_shot_edit，dialogue_character_id 是另一部短剧的角色
- **THEN** 工具返回错误，不创建提案

#### Scenario: 他人私有素材

- **WHEN** 模型调用 search_asset_library，素材库中有其他用户的私有音效
- **THEN** 结果不包含该素材

## ADDED Requirements

### Requirement: 向用户提问

助手 SHALL 能通过 ask_user 工具向用户提出结构化问题（文本、单选、多选，最多 12 个问题，选择题 2 至 8 个选项）。调用 ask_user 后系统 SHALL 结束本轮并在事件流中发出 question 事件，SHALL NOT 继续调用模型；用户的回答作为下一条普通消息提交。

#### Scenario: 信息不足时提问

- **WHEN** 用户说"加一个反派"，agent 调用 ask_user 询问反派的身份与出场集数
- **THEN** 事件流收到 question 事件与 done，本轮任务成功结束，未再调用模型
