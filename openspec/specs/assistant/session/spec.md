# assistant/session Specification

## Purpose
定义创作助手的会话与对话轮次：每轮对应一条 ASSISTANT_TURN 任务并由 Celery 执行 agent 循环，事件经流式接口推送，受预算与取消控制，工具只能访问会话所属短剧的数据。

## Requirements

### Requirement: 会话与轮次

系统 SHALL 支持用户针对某个短剧创建助手会话。每条用户消息 SHALL 创建一条 ASSISTANT_TURN 类型的 TaskRecord，并由 Celery 异步执行 agent 循环。同一会话同一时刻 SHALL 只允许一个运行中的轮次，并发提交 SHALL 返回 409。会话 SHALL 只对创建者可读写，管理员可读。

会话的写操作（提交消息、触发协作、手动压缩、会话树导航）SHALL 校验当前用户对该短剧仍有写权限，SHALL NOT 仅凭会话归属放行；权限在会话创建后被收回时，上述操作 SHALL 返回 403。会话树导航 SHALL 与其他写操作一致地在存在运行中轮次时拒绝（409），避免并发写同一会话树导致其中一方的修改被静默覆盖。导航触发的辅助模型调用（如分支摘要生成）SHALL 计入该会话的预算与限流约束，SHALL NOT 成为不受预算与频率限制的付费路径。

#### Scenario: 并发提交

- **WHEN** 上一轮尚未结束时用户又发了一条消息
- **THEN** 返回 409，不创建新的 TaskRecord

#### Scenario: 权限被收回后导航

- **WHEN** 用户创建会话后被降级为只读成员，随后调用会话树导航接口
- **THEN** 返回 403，不修改会话树，不产生任何模型调用

#### Scenario: 权限被收回后手动压缩

- **WHEN** 用户创建会话后被降级为只读成员，随后调用手动压缩接口
- **THEN** 返回 403，不修改会话树，不生成压缩摘要，不产生任何模型调用

#### Scenario: 轮次运行中导航

- **WHEN** 上一轮对话尚未结束时用户调用会话树导航接口
- **THEN** 返回 409，会话树不变

#### Scenario: 轮次运行中手动压缩

- **WHEN** 上一轮对话尚未结束时用户调用手动压缩接口
- **THEN** 返回 409，不修改会话树，不生成压缩摘要

#### Scenario: 导航的分支摘要受预算与限流约束

- **WHEN** 用户触发一次会产生分支摘要的导航
- **THEN** 该次模型调用的费用计入会话预算
- **AND** 调用受与其他模型调用相同的频率限制

### Requirement: 事件流

agent 循环 SHALL 将 message、tool_call、tool_result、proposal、error、budget_exceeded、cancelled、done 事件写入会话对应的 Redis Stream。系统 SHALL 提供基于 cursor 的长轮询接口，单次最长阻塞 25 秒。持久化数据以数据库中的 AssistantMessage 为准，Stream 只用于实时推送。

#### Scenario: 刷新后续接

- **WHEN** 用户在一轮对话执行中刷新页面
- **THEN** 前端拉取会话详情获得已落库的消息，再用最后的 cursor 继续订阅，看到后续事件和 done

### Requirement: 预算与取消

每轮 SHALL 受 assistant_budget 的 max_iterations、max_tool_calls 约束，会话累计费用 SHALL 受 max_cost 约束；超出时 SHALL 终止本轮并发出 budget_exceeded。用户 SHALL 能取消运行中的轮次，循环在下一次迭代前检查并退出。所有模型调用 SHALL 写入 CostRecord，并关联 ASSISTANT_TURN TaskRecord。

预算字段 SHALL 区分"未配置"与"显式不限制"两种状态：字段缺失 SHALL 使用系统默认值；字段显式为 `null` SHALL 表示不限制并覆盖默认值；正数 SHALL 表示限制到该值。系统 SHALL NOT 把用户显式提交的 `null` 当作未配置而回退到默认值，否则用户将无法关闭一项默认开启的限制。

`null` 仅 SHALL 被金额类字段（`max_cost`、`max_collab_cost`）接受。"不限制"对迭代次数与工具调用次数没有合理语义，且这些字段由下游按整数消费，因此 `max_iterations` 与 `max_tool_calls` SHALL 拒绝 `null`。

#### Scenario: 超出预算

- **WHEN** 会话累计费用达到 max_cost
- **THEN** 本轮停止，事件流收到 budget_exceeded，后续消息仍可提交，但会立即被拒绝，直到管理员调高预算

#### Scenario: 字段缺失使用默认值

- **WHEN** assistant_budget 未包含 `max_collab_cost`
- **THEN** 生效值为系统默认值 ¥1.00

#### Scenario: 显式不限制覆盖默认值

- **WHEN** assistant_budget 显式包含 `max_collab_cost: null`
- **THEN** 生效值为不限制，不回落默认值

#### Scenario: 迭代次数不接受不限制

- **WHEN** 客户端提交 `max_iterations: null` 或 `max_tool_calls: null`
- **THEN** 返回 400，说明该字段须为正整数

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

### Requirement: 向用户提问

助手 SHALL 能通过 ask_user 工具向用户提出结构化问题（文本、单选、多选，最多 12 个问题，选择题 2 至 8 个选项）。调用 ask_user 后系统 SHALL 结束本轮并在事件流中发出 question 事件，SHALL NOT 继续调用模型；用户的回答作为下一条普通消息提交。

#### Scenario: 信息不足时提问

- **WHEN** 用户说"加一个反派"，agent 调用 ask_user 询问反派的身份与出场集数
- **THEN** 事件流收到 question 事件与 done，本轮任务成功结束，未再调用模型

### Requirement: 工具错误分类

系统 SHALL 将工具调用异常分类为 TRANSIENT（瞬时故障，重试可能成功）、VALIDATION（入参校验失败，确定性）、PERMANENT（未找到/权限/未知工具/确定性业务错误，确定性）。分类决定后续处置。

#### Scenario: 网络超时分类

- **WHEN** 工具内部发生 httpx 超时或数据库连接抖动
- **THEN** 该异常被分类为 TRANSIENT

#### Scenario: 校验失败分类

- **WHEN** 工具入参未通过 JSON schema 校验
- **THEN** 该错误被分类为 VALIDATION

#### Scenario: 资源不存在分类

- **WHEN** 工具查询的场景/镜头在本剧内不存在
- **THEN** 该错误被分类为 PERMANENT

### Requirement: TRANSIENT 确定性重试

对分类为 TRANSIENT 的工具错误，系统 SHALL 在单工具尝试上限内按指数退避确定性重试；重试成功 SHALL 返回正常结果并把 attempts/retries 记入 span。达到上限仍失败 SHALL 终止该调用。

#### Scenario: 瞬时错误重试成功

- **WHEN** 工具首次抛出数据库连接抖动（TRANSIENT），第二次成功
- **THEN** 该调用返回正常结果，span 记 attempts=2、retries=1

#### Scenario: 瞬时错误重试耗尽

- **WHEN** 工具连续失败达到单工具尝试上限
- **THEN** 终止该调用，返回带 error_class 的错误 tool_result，不再重试

### Requirement: VALIDATION 参数自动修复

对 VALIDATION 错误，系统 SHALL 先尝试一次确定性参数修复（字符串数字转整数、剥离未声明字段、超长截断、单元素数组解包），修复后重新校验；通过则继续执行并记 repaired=true。仍不通过 SHALL 进入降级或终止，SHALL NOT 盲目重试。

#### Scenario: 字符串数字自动修复

- **WHEN** 模型把 scene_id 传成 "12" 而schema 要求整数
- **THEN** 自动修复为 12，重新校验通过，正常执行，span 记 repaired=true

#### Scenario: 不可修复的校验错误

- **WHEN** 必填参数整体缺失，自动修复无法补全
- **THEN** 不重试，进入降级或终止

### Requirement: 降级备用工具

工具 SHALL 可声明备用工具（fallback）。当主工具发生 VALIDATION 或 PERMANENT 错误且无法修复时，系统 SHALL 尝试其备用工具（若有且未试过）。降级时单工具尝试计数重置，但整轮全局工具尝试计数 SHALL NOT 重置；SHALL 防止主/备工具互相降级成环。

#### Scenario: 主工具失败降级成功

- **WHEN** 主工具 PERMANENT 失败且声明了备用工具
- **THEN** 调用备用工具，成功则返回其结果，span 记录降级过程

#### Scenario: 降级防环

- **WHEN** 主备工具互相声明为对方 fallback
- **THEN** 每个工具只降级一次（tried 集合），不会无限互降

### Requirement: 硬终止条件（防无限调用）

系统 SHALL 提供两层硬上限：单工具尝试上限（max_tool_attempts）与整轮全局工具尝试上限（max_total_tool_attempts）。重试、修复、降级均 SHALL 消耗计数；两个计数器 SHALL 单调递增，因此工具调用状态机 SHALL 必然在有限步内到达终止分支，SHALL NOT 无限调用。每个终止分支 SHALL 返回带 error_class 的错误 tool_result 并记 span.status=error，SHALL 额外推送 tool_error 事件以便前端区分「重试中 / 已终止」。

#### Scenario: 单工具尝试上限

- **WHEN** 某工具重试次数达到 max_tool_attempts
- **THEN** 终止该调用，返回错误 tool_result，推送 tool_error

#### Scenario: 全局尝试预算

- **WHEN** 整轮工具尝试总数（含重试/修复/降级）达到 max_total_tool_attempts
- **THEN** 终止当前调用，后续工具调用不再执行重试

#### Scenario: PERMANENT 直接停止

- **WHEN** 工具发生 PERMANENT 错误且无可用备用工具
- **THEN** 立即终止（不重试），返回错误 tool_result 并推送 tool_error

### Requirement: 轮次 trace 查询端点

系统 SHALL 提供 GET /api/assistant/sessions/{session_id}/turns/{record_id}/trace/ 端点，返回某轮的 trace（含 spans / totals / evals），供前端渲染调用瀑布图与 token/费用归因。访问 SHALL 限定为会话属主或管理员（会话按属主隔离，非属主查询按既有会话端点约定返回 404）；record 须属于该会话。轮次尚未产出 trace 时 SHALL 返回 status 而非 404（轮次可能仍在运行）。

#### Scenario: 读取已完成轮次的 trace

- **WHEN** 会话属主请求一条终态轮次的 trace
- **THEN** 返回 200，含 task_record_id / status / trace（trace_id、outcome、totals、spans、evals）

#### Scenario: 轮次仍运行中

- **WHEN** 请求的轮次尚未写入 trace
- **THEN** 返回 task_record_id 与 status，不返回 trace、不视为错误

#### Scenario: 越权访问

- **WHEN** 非属主且非管理员请求他人会话的轮次 trace
- **THEN** 会话查询按属主隔离返回 404（与会话 retrieve 端点一致）

### Requirement: 既有预算与取消语义不回归

本韧性机制 SHALL NOT 削弱既有约束：max_iterations、max_tool_calls、max_cost 预算与用户取消 SHALL 继续生效；重试引入的额外耗时/token SHALL 受上述既有预算与新硬上限共同约束。eval 钩子与 trace SHALL 在预算耗尽/取消时仍正常收尾（写 trace、emit done）。

#### Scenario: 取消时收尾

- **WHEN** 工具重试期间用户取消轮次
- **THEN** 循环在下个检查点退出，trace 落库并 emit done（outcome=cancelled）

#### Scenario: 预算耗尽收尾

- **WHEN** 重试导致会话费用达到 max_cost
- **THEN** 循环终止并 emit budget_exceeded，trace 记录已发生的 span

### Requirement: 会话与消息接口序列化契约

会话详情与列表接口 SHALL 在标准字段之外返回以下服务端派生字段：`running_task_id`（当前运行中轮次的 TaskRecord id，无运行中轮次时为 `null`）、`last_cursor`（会话事件流最新 cursor，初始为 `"0-0"`）、`max_cost`（当前生效的会话费用上限，未配置为 `null`，配置时为字符串形式）。这三个字段 SHALL 只读，客户端写入 SHALL 被忽略。用户提交消息的接口 SHALL 返回 HTTP 202 与 `{task_record_id, cursor, seq, message}`：`task_record_id` 为本轮 ASSISTANT_TURN 任务 id，`cursor` 为提交时的最新事件 cursor，`message` 为已落库的用户消息序列化结果。

#### Scenario: 刷新后续接

- **WHEN** 客户端 GET /api/assistant/sessions/{id}/
- **THEN** 响应包含 `running_task_id`、`last_cursor`、`max_cost`
- **AND** 存在运行中轮次时 `running_task_id` 为该任务 id，否则为 `null`
- **AND** 未配置 `assistant_budget.max_cost` 时 `max_cost` 为 `null`

#### Scenario: 提交消息

- **WHEN** 用户向空闲会话 POST /api/assistant/sessions/{id}/messages/
- **THEN** 返回 HTTP 202
- **AND** 响应体包含 `task_record_id`、`cursor`、`seq` 与 `message`，其中 `message.role` 为 `user`

### Requirement: 轮次投递幂等

轮次执行 SHALL 以数据库中的任务状态作为唯一权威：执行前系统 SHALL 以原子方式把待执行（PENDING）记录转为运行中（RUNNING）。当该转换未成功时，系统 SHALL 区分两种情况——记录已是运行中（另一执行者正在处理）或记录已是终态（重复投递）。两种情况下系统 SHALL NOT 执行 agent 循环，SHALL NOT 改写记录的终态（状态、完成时间、输出摘要），SHALL NOT 为该轮次重复写入评估指标或 trace。

#### Scenario: 重复投递已成功的轮次

- **WHEN** 一条已成功（SUCCESS）的轮次记录被消息队列重复投递
- **THEN** 记录状态仍为 SUCCESS，完成时间与输出摘要不变
- **AND** 该轮次的评估指标与 trace 不新增记录

#### Scenario: 重复投递已失败的轮次

- **WHEN** 一条已失败（FAILED）的轮次记录被重复投递
- **THEN** 记录状态仍为 FAILED，错误信息与输出摘要不变

#### Scenario: 并发执行者已在运行

- **WHEN** 两个执行者同时消费同一轮次，先到者已把记录转为运行中
- **THEN** 后到者不执行循环、不改写状态，仅记录日志后返回

#### Scenario: 正常取消

- **WHEN** 用户取消一条待执行轮次，随后该轮次被消费
- **THEN** 记录以取消（CANCELLED）收尾，推送 done 事件（outcome=cancelled）

### Requirement: 参数自动修复不击穿轮次

系统的工具执行 SHALL 对模型给出的任意入参保持健壮：模型输出属不可信输入，任何入参形态都 SHALL 以工具调用失败（`is_error` 结果）的形式返回给模型，SHALL NOT 使整个轮次失败、SHALL NOT 丢弃本轮已收集的工具结果。

参数自动修复 SHALL 位于该降级边界之内：修复逻辑自身抛出的异常 SHALL 被捕获并按校验失败处理（走降级或终止），SHALL NOT 传播到轮次循环。修复的判定条件与转换操作 SHALL 使用同一口径——被判定为可转换的值 SHALL 能被成功转换，SHALL NOT 出现"判定通过但转换抛异常"的情形。

#### Scenario: 畸形负号数字

- **WHEN** 模型把整型参数传成 `"--5"`
- **THEN** 该工具调用返回 `is_error` 结果说明入参校验失败
- **AND** 本轮继续执行，不标记为错误结束，已收集的工具结果保留

#### Scenario: 修复逻辑自身失败

- **WHEN** 自动修复在处理某个入参时抛出异常
- **THEN** 异常被捕获并转为校验失败，走既有的降级/终止路径

#### Scenario: 正常修复不受影响

- **WHEN** 模型把 `scene_id` 传成 `"12"`
- **THEN** 仍自动修复为 12 并正常执行，`repaired` 标记为真
