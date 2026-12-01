# Spec Delta

## Purpose

在助手会话的工具调用层引入 harness 级韧性：错误分类、确定性重试、参数自动修复、降级备用工具，以及硬终止条件，确保既有预算/取消语义不回归且不存在无限调用。

## ADDED Requirements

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
