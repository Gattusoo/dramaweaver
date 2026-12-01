# assistant/tool-registry Specification

## Purpose
让助手工具集可由数据库扩展而无需重启：注册表存储纯函数工具定义，经静态检查与隔离子进程沙箱执行后并入模型工具面；提供有界、防递归的链式调用。本地单人自建小工具即受益，并为企业期工具市场提供安全试验床。

## Requirements

### Requirement: 工具注册表实体

系统 SHALL 提供 `ToolRegistry` 实体：全局唯一且符合 slug 格式的 `tool_name`、类型 `OFFICIAL`/`CUSTOM`、分类、描述、JSON 入参 schema、handler 源码、作者、`is_verified`、`is_active`、可选的安装溯源 `installed_from`、单调递增 `version` 与时间戳。创建与更新 SHALL 通过同一静态检查（语法编译、handler 契约、import 白名单、schema 结构），检查失败 SHALL 整体拒绝且不留半更新。创建或重命名 SHALL 拒绝与内置工具或已有注册表工具重名。更新 SHALL 校验 `expected_version`，不匹配时返回冲突错误。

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

系统 SHALL 提供工具管理接口：登录用户可创建、更新、删除、启停自己的 CUSTOM 工具（更新校验乐观版本）；平台管理员可额外创建 OFFICIAL 工具、执行审核动作（verify/reject/revoke）、管理任意条目。创建与更新 SHALL 复用静态检查；创建 SHALL 默认停用。系统 SHALL 提供试运行端点，仅作者与平台管理员可用，以样例入参走同一沙箱（超时与上限减半），SHALL NOT 产生提案或接触会话。创建与试运行 SHALL 按用户节流。审核动作 SHALL 落审计日志（动作、操作者、附注、时间）；驳回与下架 SHALL 必填附注，且驳回原因 SHALL 回显给条目作者。

#### Scenario: 用户创建并试运行

- **WHEN** 用户创建工具后以样例入参调用试运行端点
- **THEN** 返回沙箱执行结果或错误详情，工具状态不变

#### Scenario: 非作者越权操作

- **WHEN** 普通用户尝试删除他人工具或调用审核端点
- **THEN** 返回 403，无任何变更

#### Scenario: 试运行不触碰业务数据

- **WHEN** 试运行的 handler 试图访问数据库或会话
- **THEN** 沙箱内无相应能力，执行失败并返回确定性错误

#### Scenario: 审核驳回并附原因

- **WHEN** 平台管理员对未验证条目调用驳回端点并附附注
- **THEN** 条目被停用、审计日志记录驳回与附注，作者在条目详情中看到驳回附注

#### Scenario: 下架已验证工具

- **WHEN** 平台管理员对已验证条目调用下架端点并附附注
- **THEN** `is_verified` 与 `is_active` 置 False、缓存失效、审计日志记录下架；已安装副本不受影响

#### Scenario: 普通用户无权审核

- **WHEN** 非管理员调用驳回或下架端点
- **THEN** 返回 403，无任何变更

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

### Requirement: 工具市场列表

系统 SHALL 提供市场目录接口，返回全部已验证的 OFFICIAL 工具，含评分聚合（均分与计数）、安装计数与分类过滤、关键词搜索。注册表开关关闭时市场 SHALL 返回空目录并标记未启用。市场条目 SHALL NOT 包含 handler 源码。

#### Scenario: 浏览市场目录

- **WHEN** 登录用户请求市场列表
- **THEN** 返回全部 verified OFFICIAL 条目及评分聚合与安装计数，不含 handler_code

#### Scenario: 分类与关键词过滤

- **WHEN** 请求带分类或关键词参数
- **THEN** 仅返回匹配条目

#### Scenario: 开关关闭时市场为空

- **WHEN** `ENABLE_TOOL_REGISTRY` 关闭时请求市场列表
- **THEN** 返回空目录与未启用标记，与既有 list 形状一致

### Requirement: 复制式安装

系统 SHALL 提供安装端点：登录用户可将市场条目安装为本地 CUSTOM 副本，复制其 handler/schema/描述/分类，记录安装溯源指向源条目，副本默认停用、独立启停/更新/删除。副本工具名 SHALL 为源名与用户标识的确定性组合（保证全局唯一）；同一用户重复安装同一源 SHALL 幂等返回既有副本；副本名被占用 SHALL 返回冲突并要求改名。源条目后续变更 SHALL NOT 影响已安装副本；源下架 SHALL NOT 追溯卸载副本。

#### Scenario: 安装市场工具

- **WHEN** 用户对市场条目调用安装端点
- **THEN** 创建 CUSTOM 副本（默认停用、溯源指向源、名为源名+用户后缀），可独立激活使用

#### Scenario: 重复安装幂等

- **WHEN** 用户对同一市场条目再次安装
- **THEN** 返回既有副本，不产生重复条目

#### Scenario: 副本名被占用

- **WHEN** 副本名已被他人或自建条目占用
- **THEN** 返回 409 冲突，不创建副本

#### Scenario: 副本独立于源

- **WHEN** 源条目被下架或更新
- **THEN** 已安装副本的可见性与行为不变

### Requirement: 评分评论

系统 SHALL 提供评分端点：登录用户可对可见工具提交 1-5 分评分与可选评论，同一用户对同一工具重复评分 SHALL 覆盖既有评分。用户 SHALL NOT 评自己的工具；不可见工具按不存在处理。工具详情 SHALL 回显该用户的评分；市场列表 SHALL 回显评分聚合。

#### Scenario: 评分并回显聚合

- **WHEN** 两个用户分别评分 4 与 5 分
- **THEN** 市场列表均分为 4.5、计数为 2，各详情回显自己的评分

#### Scenario: 重复评分覆盖

- **WHEN** 用户对已评工具再次提交不同评分
- **THEN** 旧评分被覆盖，计数不变

#### Scenario: 作者不能自评

- **WHEN** 工具作者对自己的工具评分
- **THEN** 返回 400，不产生评分记录

#### Scenario: 不可见工具不可评

- **WHEN** 用户对他人未验证或未激活的工具评分
- **THEN** 返回 404，不泄露存在性

### Requirement: 审核队列

系统 SHALL 提供审核队列接口（仅平台管理员）：列出已送审且尚无终局审核动作（验证/驳回/下架）的条目。作者 SHALL 可对未验证条目送审表达审核意图，送审 SHALL 落审计日志。

#### Scenario: 作者送审

- **WHEN** 作者对自己的未验证条目调用送审端点
- **THEN** 审计日志记录送审动作

#### Scenario: 队列只含待审条目

- **WHEN** 管理员请求审核队列
- **THEN** 返回已送审且无终局动作的条目，已验证/已驳回条目不在列

#### Scenario: 非管理员不可见队列

- **WHEN** 普通用户请求审核队列
- **THEN** 返回 403

### Requirement: 工具文档自动生成

系统 SHALL 提供文档端点：从工具元数据（名称/分类/描述/入参 schema）确定性生成 Markdown 使用文档，含参数表（名称/类型/必填）与按 schema 类型生成的最小示例入参，SHALL NOT 调用模型、SHALL NOT 包含 handler 源码。作者与平台管理员可生成任意自己可管理的条目；已验证官方工具的文档对全部登录用户可读。

#### Scenario: 生成含参数表的文档

- **WHEN** 对 schema 声明两个参数（其一必填）的工具请求文档
- **THEN** 返回的 Markdown 含参数表且必填标记正确，不含源码

#### Scenario: 全类型示例入参

- **WHEN** 工具 schema 含 string/number/boolean/array/object 五类参数
- **THEN** 示例 args 按类型生成对应最小值

#### Scenario: 非作者不可读未验证工具文档

- **WHEN** 普通用户请求他人未验证工具的文档
- **THEN** 返回 404，不泄露存在性

### Requirement: 官方网络工具 web_fetch

系统 SHALL 提供内置工具 `web_fetch`：以 HTTP GET 抓取文本内容，出站前 SHALL 校验 scheme（仅 http/https）、域名白名单（精确匹配、空名单即工具不注册不执行）、内网与保留地址拒绝、真实对端校验（DNS rebinding 防护）与重定向逐跳重复全部校验（上限 3 跳）。响应 SHALL 受超时与字节上限约束（超限截断并标记）。任何校验失败或网络错误 SHALL 作为确定性工具错误返回，SHALL NOT 重试。注册表沙箱 SHALL 保持零网络不变。

#### Scenario: 白名单内抓取成功

- **WHEN** 模型对白名单域名 URL 调用 web_fetch
- **THEN** 返回状态码、内容类型与截断约束内的文本

#### Scenario: 白名单外域名被拒

- **WHEN** URL 的 host 不在白名单内
- **THEN** 返回确定性错误，不发起连接

#### Scenario: 内网地址被拒

- **WHEN** URL 解析到内网、保留或云元数据地址
- **THEN** 返回确定性错误，不发起连接

#### Scenario: 重定向逐跳校验

- **WHEN** 白名单域名 302 重定向到白名单外地址
- **THEN** 跳转被拒绝并返回确定性错误

#### Scenario: 空白名单时工具不注册

- **WHEN** `WEB_FETCH_ALLOWED_HOSTS` 未配置或为空
- **THEN** web_fetch 不出现在工具列表，模型不可调用

#### Scenario: 响应超限截断

- **WHEN** 响应体超过字节上限
- **THEN** 返回截断文本并带截断标记

### Requirement: 官方工具预填充

系统 SHALL 提供幂等管理命令预填充官方纯函数工具（全部仅依赖既有沙箱 import 白名单），预填充条目 SHALL 为 OFFICIAL 且已验证、默认停用，重复执行 SHALL 跳过既有条目。

#### Scenario: 预填充十个官方工具

- **WHEN** 执行预填充命令于空注册表
- **THEN** 创建 10 条 OFFICIAL 已验证停用条目，均有合法 handler 与 schema

#### Scenario: 重复执行幂等

- **WHEN** 再次执行预填充命令
- **THEN** 既有条目跳过不更新，输出跳过计数
