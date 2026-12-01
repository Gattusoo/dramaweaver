# Tasks

## 1. Celery 集成

- [x] 1.1 添加 celery, redis 到 pyproject.toml
- [x] 1.2 创建 shortplay/celery.py（Celery app, broker=redis, backend=redis）
- [x] 1.3 settings.py 配置 CELERY_BROKER_URL / CELERY_RESULT_BACKEND
- [x] 1.4 在 __init__.py 中加载 celery app
- [x] 1.5 uv sync 安装依赖

## 2. 状态机

- [x] 2.1 定义 Play status 枚举和合法转换（DRAFT->OUTLINING->...->PUBLISHED）
- [x] 2.2 定义 Episode status 枚举和合法转换（PENDING->...->COMPLETED）
- [x] 2.3 实现状态转换校验函数（拒绝非法跳转）
- [x] 2.4 实现 Play status 汇总逻辑（所有 Episode COMPLETED -> Play COMPLETED）

## 3. Task Dispatcher

- [x] 3.1 实现事件监听机制（实体 status 变化触发 handler）
- [x] 3.2 实现 outline 完成后派发 episode_script（并行 group）
- [x] 3.3 实现 episode_script 完成后派发 character_ref + storyboard
- [x] 3.4 实现 storyboard 完成后派发 image_gen + tts_gen（并行）
- [x] 3.5 实现某集所有 Asset READY 后派发 video_compose（chord 汇总）
- [x] 3.6 实现 TaskRecord 生命周期管理（PENDING/RUNNING/SUCCESS/FAILED/RETRYING）

## 4. 版本管理与依赖

- [x] 4.1 实现新版本 Asset 创建时旧版本标 SUPERSEDED
- [x] 4.2 实现新版本 READY 时更新 current_*_asset FK
- [x] 4.3 实现依赖级联失效（递归 SUPERSEDED 下游）
- [x] 4.4 实现级联查询（查某 Asset 的所有传递依赖下游）

## 5. 审核检查点

- [x] 5.1 实现根据 audit_mode 判断是否暂停
- [x] 5.2 实现暂停状态标记（PAUSED_AT_OUTLINE / PAUSED_AT_SCRIPT / PAUSED_AT_ASSETS）
- [x] 5.3 实现 POST /api/plays/{id}/approve/ 端点
- [x] 5.4 审核通过后创建 ReviewLog 并恢复流水线
- [x] 5.5 实现 POST /api/plays/{id}/reject/ 端点（驳回后回到上一步）

## 6. 重做机制

- [x] 6.1 实现 POST /api/plays/{id}/redo/ 端点（接受 granularity + target_id）
- [x] 6.2 实现 SHOT 粒度重做（单 Shot Asset 失效 + 重派）
- [x] 6.3 实现 SCENE 粒度重做（Scene 下所有 Shot 失效 + 重派）
- [x] 6.4 实现 EPISODE 粒度重做（Episode 下全部失效 + 从剧本重新开始）
- [x] 6.5 重做时级联失效下游 Asset

## 7. 验证

- [x] 7.1 测试状态机合法/非法转换
- [x] 7.2 测试 Task Dispatcher 事件派发
- [x] 7.3 测试版本管理（新版本+旧版本 SUPERSEDED）
- [x] 7.4 测试级联失效
- [x] 7.5 测试 3 种审核模式
- [x] 7.6 测试 3 种重做粒度

## 依赖关系

- 前置: backend-data-model, backend-auth-permissions, backend-ai-gateway
- 后续: backend-production-steps
