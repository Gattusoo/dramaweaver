# Spec Delta

## Purpose

让助手工具集可由数据库扩展而无需重启：注册表存储纯函数工具定义，经静态检查与隔离子进程沙箱执行后并入模型工具面；提供有界、防递归的链式调用。本地单人自建小工具即受益，并为企业期工具市场提供安全试验床。

## ADDED Requirements

### Requirement: 工具注册表实体

系统 SHALL 提供 `ToolRegistry` 实体：全局唯一且符合 slug 格式的 `tool_name`、类型 `OFFICIAL`/`CUSTOM`、分类、描述、JSON 入参 schema、handler 源码、作者、`is_verified`、`is_active`、单调递增 `version` 与时间戳。创建与更新 SHALL 通过同一静态检查（语法编译、handler 契约、import 白名单、schema 结构），检查失败 SHALL 整体拒绝且不留半更新。创建或重命名 SHALL 拒绝与内置工具或已有注册表工具重名。更新 SHALL 校验 `expected_version`，不匹配时返回冲突错误。

#### Scenario: 创建合法自定义工具

- **WHEN** 登录用户提交 tool_name 唯一、handler 为白名单纯函数契约的自定义工具
- **THEN** 创建成功，`tool_type=CUSTOM`、`is_active=False`、`version=1`

#### Scenario: 与内置工具重名

- **WHEN** 创建名为 `get_scene` 的注册表工具
- **THEN** 返回 400 指明与内置工具重名，不创建记录

#### Scenario: handler 缺少 run 函数

- **WHEN** 提交的 handler_code 顶层没有单参数 `run` 函数
- **THEN** 静态检查失败，创建被拒绝并返回具体原因

#### Scenario: 并发更新冲突

- **WHEN** 两个请求基于同一 version 更新同一工具
- **THEN** 先提交者成功，后提交者收到 409 冲突

### Requirement: 动态加载与容错

已启用且对当前用户可见的注册表工具 SHALL 在会话轮次开始时并入发给模型的工具列表，并在工具执行时于内置注册表未命中后回退查找；新增与停用 SHALL 无需重启服务生效（停用允许不超过配置 TTL 的延迟）。单个注册表条目的读取或编译失败 SHALL 被跳过并记录日志，SHALL NOT 使工具列表构建、轮次执行或任意接口失败。注册表工具调用 SHALL 计入既有工具预算与韧性计数。加载时若与内置工具撞名，注册表条目 SHALL 让位且不覆盖内置工具语义。

#### Scenario: 新增工具下一轮可用

- **WHEN** 用户激活一个已试运行通过的自定义工具后开启新会话轮次
- **THEN** 模型收到该工具的 name/description/schema 并可调用

#### Scenario: 坏条目不拖垮轮次

- **WHEN** 某条目 handler 源码在读取后无法编译，其余条目合法
- **THEN** 工具列表包含其余合法条目，轮次正常执行

#### Scenario: 停用后不可再调用

- **WHEN** 工具被停用且 TTL 过期后模型仍尝试调用
- **THEN** 返回未知工具错误，不执行 handler

#### Scenario: 调用计入预算

- **WHEN** 模型连续调用注册表工具直至达到 max_tool_calls
- **THEN** 后续调用被预算终止，行为与内置工具一致

### Requirement: 沙箱执行边界

注册表工具 handler SHALL 以纯函数契约（单参数 `run(args: dict) -> dict`，JSON 进 JSON 出）在隔离子进程中执行：解释器隔离模式、import 白名单、builtins 裁剪、墙钟超时与输出上限。子进程 SHALL NOT 继承宿主环境变量、SHALL NOT 拥有网络、文件、数据库或再次派生进程的能力，SHALL NOT 接触会话与短剧数据。超时、崩溃、输出超限或结果不可序列化 SHALL 作为确定性错误返回给模型，SHALL NOT 重试。沙箱的隔离强度以实际实现的进程级边界为准（墙钟超时与输出上限），SHALL NOT 声称未实现的内存或 CPU 配额。

#### Scenario: 白名单内纯计算正常执行

- **WHEN** handler 仅 import json 与 math 并返回计算结果
- **THEN** 结果以 tool_result 返回给模型，计入预算

#### Scenario: 访问被裁剪的 builtins

- **WHEN** handler 调用 `open` 或 `eval`
- **THEN** 执行失败，错误作为确定性 tool_result 返回，不重试，宿主进程无影响

#### Scenario: 死循环超时

- **WHEN** handler 包含无限循环运行超过配置超时
- **THEN** 子进程被终止，模型收到超时错误，轮次继续

#### Scenario: import 白名单外的模块

- **WHEN** 创建时 handler 声明 `import subprocess`
- **THEN** 静态检查在创建阶段拒绝，不进入运行期

#### Scenario: 无法再次派生进程或联网

- **WHEN** handler 尝试通过任何白名单途径发起网络请求或启动子进程
- **THEN** 白名单不包含相应模块，该能力在沙箱内不存在

### Requirement: 可见性最小化

对模型可见的注册表工具 SHALL 仅为：当前用户自己的 CUSTOM 工具，或 `is_verified=True` 的 OFFICIAL 工具，且均须 `is_active=True`。他人未验证工具 SHALL 对模型不可见；工具元数据列表中，未验证 OFFICIAL 工具对非管理员 SHALL 不可见，handler 源码 SHALL 仅对作者与平台管理员可见。执行时 SHALL 校验可见性，不可见或停用的工具按未知工具处理，SHALL NOT 泄露其存在性。注册表工具 SHALL NOT 接触会话、短剧或任何数据库数据；需要业务数据的工具 SHALL 作为内置工具实现。

#### Scenario: 他人未验证工具不可见

- **WHEN** 用户 B 创建未激活/未验证的工具后，用户 A 的 agent 轮次开始
- **THEN** A 的工具列表不含该工具；模型调用该名字得到未知工具错误

#### Scenario: 源码不外泄

- **WHEN** 普通用户读取他人 verified OFFICIAL 工具详情
- **THEN** 响应不含 handler_code，仅含元数据

#### Scenario: 平台管理员验证工具

- **WHEN** 平台管理员对某 OFFICIAL 工具调用验证端点
- **THEN** `is_verified=True`，此后对所有用户的模型可见（若 is_active）

### Requirement: 自定义工具管理 API

系统 SHALL 提供工具管理接口：登录用户可创建、更新、删除、启停自己的 CUSTOM 工具（更新校验乐观版本）；平台管理员可额外创建 OFFICIAL 工具、置 verified、管理任意条目。创建与更新 SHALL 复用静态检查；创建 SHALL 默认停用。系统 SHALL 提供试运行端点，仅作者与平台管理员可用，以样例入参走同一沙箱（超时与上限减半），SHALL NOT 产生提案或接触会话。创建与试运行 SHALL 按用户节流。

#### Scenario: 用户创建并试运行

- **WHEN** 用户创建工具后以样例入参调用试运行端点
- **THEN** 返回沙箱执行结果或错误详情，工具状态不变

#### Scenario: 非作者越权操作

- **WHEN** 普通用户尝试删除他人工具或调用 verify 端点
- **THEN** 返回 403，无任何变更

#### Scenario: 试运行不触碰业务数据

- **WHEN** 试运行的 handler 试图访问数据库或会话
- **THEN** 沙箱内无相应能力，执行失败并返回确定性错误

### Requirement: 链式调用

系统 SHALL 提供内置工具 `chain_tools`，按序执行至多配置上限（默认 5）个步骤，步骤 SHALL 仅允许注册表工具且 SHALL 禁止引用链式工具自身（静态拒绝）。每一步 SHALL 收到上一步结果（以 `prev` 键合并且键冲突时该步骤定义被拒绝）；任一步失败时 SHALL 返回已完成的部分结果与失败位置。链式调用 SHALL 计一次工具调用，各步骤 SHALL 各自计入工具预算，SHALL NOT 被用于绕过预算上限。

#### Scenario: 三步链正常执行

- **WHEN** 模型调用 chain_tools 传入三个注册表工具步骤
- **THEN** 逐步执行，各步收到 prev，返回全部结果

#### Scenario: 中间步骤失败

- **WHEN** 第二步执行失败
- **THEN** 返回第一步结果、失败位置与错误，后续步骤不执行

#### Scenario: 递归被拒绝

- **WHEN** 步骤列表中包含 chain_tools 自身
- **THEN** 调用被拒绝并返回错误，不执行任何步骤

#### Scenario: 步骤计入预算

- **WHEN** 五步链在全局尝试预算仅剩两次时执行
- **THEN** 链在预算耗尽处终止，行为与直接多次调用一致

### Requirement: 开关与零暴露

`ENABLE_TOOL_REGISTRY` 默认 SHALL 为关闭。关闭时注册表工具 SHALL 不出现在工具列表与执行回退中，管理接口 SHALL 不暴露写路径（列表返回空并标记未启用），`chain_tools` SHALL 不注册，系统行为 SHALL 与无本能力时一致。开启所需的全部开关与阈值 SHALL 在 settings 与配置模板中声明。

#### Scenario: 关闭时行为与现状一致

- **WHEN** 开关关闭且有历史注册表条目处于激活状态
- **THEN** 工具列表与执行结果与未建设本能力前完全一致

#### Scenario: 开关在配置层有定义

- **WHEN** 静态一致性测试扫描代码中读取的 ENABLE_ 开关
- **THEN** ENABLE_TOOL_REGISTRY 存在于 settings 且出现在配置模板中
