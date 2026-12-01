# Proposal

## Why

生产链路的 7 个步骤需要通过 Celery 异步执行，且支持暂停/恢复/回退/重做。需要一个状态机引擎驱动任务派发——根据实体状态变化自动派发下游任务，根据审核模式在检查点暂停等待人工确认，根据重做请求级联失效下游产出。Pipeline Engine 是 production-steps 的前置依赖。

## What Changes

- 集成 Celery + Redis（broker 和 backend）
- 实现 Play / Episode 状态机定义和合法转换规则
- 实现事件驱动 Task Dispatcher：实体状态变化 -> 检查依赖 -> 派发下游 Celery 任务
- 实现 Asset 版本管理：新版本就绪时更新 current_*_asset FK，旧版本标 SUPERSEDED
- 实现 Asset 依赖级联失效：Asset 被 SUPERSEDED 时递归失效所有下游
- 实现审核检查点：根据 Play.audit_mode 在关键步骤后暂停流水线
- 实现重做机制：支持 SHOT / SCENE / EPISODE 三种粒度的重做触发
- 实现 TaskRecord 生命周期管理（PENDING -> RUNNING -> SUCCESS/FAILED/RETRYING）

## Capabilities

### New Capabilities

- `pipeline/state-machine`: 状态机——Play 和 Episode 的 status 定义、合法转换规则、Episode 间状态独立、Play status 汇总逻辑
- `pipeline/task-dispatcher`: 任务派发器——状态变化触发下游任务、检查依赖就绪后并行派发、Celery group/chord 编排
- `pipeline/dependency-redo`: 依赖与重做——版本管理（current FK 更新）、SUPERSEDED 级联失效（递归）、重做粒度控制（SHOT/SCENE/EPISODE）
- `pipeline/review-checkpoints`: 审核检查点——根据 audit_mode 暂停流水线、ReviewLog 记录审核决策、审核通过后恢复流水线

### Modified Capabilities

无（新增引擎层，调用 data-model 的实体）

## Impact

- **代码**: `shortplay/pipeline/`（新增包: state_machine.py, dispatcher.py, redo.py, checkpoints.py）、`shortplay/celery.py`（Celery app 配置）、`shortplay/tasks.py`（Celery task 定义）
- **配置**: settings.py（CELERY_BROKER_URL / CELERY_RESULT_BACKEND）、pyproject.toml（celery, redis）
- **前置**: backend-data-model, backend-auth-permissions, backend-ai-gateway
