# platform/local-runtime Specification

## Purpose
为个人创作提供无需 Redis 的持久化本地运行方式，同时保留共享部署的 Celery 行为；明确任务恢复、进程边界和本机访问安全，避免轻量模式变成内存队列或公网匿名服务。

## Requirements

### Requirement: 本地任务持久化与单执行器

系统 SHALL 在 local 模式将任务提交到持久化存储，且 SHALL NOT 依赖 Redis、Celery broker 或进程内内存队列完成任务。local 模式 SHALL 仅允许一个逻辑 worker 领取任务；任务执行 SHALL 复用 shared 模式的生成业务逻辑与任务状态契约。

#### Scenario: 无 Redis 创建生成任务

- **WHEN** local 模式未配置 Redis，用户对短剧派发图片生成
- **THEN** 任务在 API 进程退出后仍可在独立本地 worker 中发现并执行，任务状态和产物与 shared 模式一致

#### Scenario: 重复启动本地 worker

- **WHEN** 同一数据目录已有活跃本地 worker，用户再次启动 worker
- **THEN** 第二个实例拒绝领取任务并给出明确提示，不产生重复生成

### Requirement: 中断恢复与重试

本地执行器 SHALL 区分待执行、执行中、重试等待和终态；重启后 SHALL 恢复待执行及到期重试任务，并将无活跃租约的执行中任务安全恢复为可重试状态。模型生成等非幂等调用 SHALL NOT 因恢复而自动重新提交：任务进入独立的 `RECOVERY_REQUIRED` 状态并记录租约丢失、最后已知阶段和需确认原因，SHALL NOT 同时显示为 FAILED。用户提供有效恢复令牌并明确确认后 SHALL 创建关联的重试记录，原任务保持审计轨迹；本地 FFmpeg 等确定性任务可按记录的边界重试。

#### Scenario: worker 重启后恢复排队任务

- **WHEN** 队列中存在 PENDING 图片任务时 worker 被停止并重启
- **THEN** 重启后该任务被领取一次，不丢失也不重复创建资产

#### Scenario: 模型请求期间进程崩溃

- **WHEN** 图片/TTS 请求已发送但尚无结果时 worker 崩溃
- **THEN** 重启后任务进入 RECOVERY_REQUIRED 并说明最后已知阶段，不自动重复提交付费生成请求

#### Scenario: 用户确认恢复

- **WHEN** 用户对 RECOVERY_REQUIRED 任务提交服务端刚返回的有效恢复令牌并确认重试
- **THEN** 系统创建带原任务关联的新执行记录；过期或重复令牌被拒绝，原审计记录不被覆盖

### Requirement: 本机访问边界

local 模式 SHALL 只绑定回环地址，并使用明确初始化的本机用户身份；非回环监听 SHALL 被拒绝。切换 local/shared 模式 SHALL NOT 改变已有短剧、用户、资产或密钥的含义，也 SHALL NOT 静默放宽 shared 模式的鉴权。

#### Scenario: 本地模式监听公网地址

- **WHEN** local 模式尝试绑定 `0.0.0.0` 或局域网地址
- **THEN** 启动被阻止并提示改用 shared 模式配置认证与访问控制

### Requirement: 运行健康状态

系统 SHALL 提供运行状态端点，返回部署模式、worker 活跃状态、数据库/媒体目录可用性及 FFmpeg/FFprobe 可用性；SHALL NOT 返回密钥、凭证或完整本地路径。

#### Scenario: 本地 worker 未运行

- **WHEN** 用户打开创作工具而 worker 未启动
- **THEN** 状态端点明确报告 worker 不活跃及待处理任务数，不将排队任务显示为正在生成
