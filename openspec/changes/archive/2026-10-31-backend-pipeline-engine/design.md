# Design

## Overview

Pipeline Engine 是生产链路的中枢神经系统。它监听实体状态变化，决定该派发什么任务，在审核检查点暂停，处理重做请求的级联失效。

## 架构

    +-------------------+
    |   DB 状态机        |
    | (Play/Episode/    |
    |  Scene/Shot/Asset |
    |  status)          |
    +--------+----------+
             |
    状态变化  |
             v
    +-------------------+
    | Task Dispatcher    |
    | 读状态->派发任务   |
    +--+--+--+------+---+
       |  |  |      |
       v  v  v      v
    LLM TTS IMAGE Video (Celery tasks, 通过 AI Gateway 调用)
       |  |  |      |
       +--+--+--+---+
          |
          v
    +-------------------+
    | 写回 DB            |
    | 更新 Asset status |
    | 更新 current FK   |
    | 检查下游依赖就绪? |
    | 是->派发下游      |
    +-------------------+

## 状态机

### Play 状态转换

    DRAFT -> OUTLINING -> SCRIPTING -> STORYBOARDING
    -> ASSET_GEN -> COMPOSING -> COMPLETED -> PUBLISHED

### Episode 状态转换（独立于 Play）

    PENDING -> SCRIPTING -> STORYBOARDING
    -> ASSET_GEN -> COMPOSING -> COMPLETED

### 合法转换校验

系统拒绝非法状态跳转（如 PENDING 直接到 COMPLETED）。

## Task Dispatcher 事件驱动

状态变化事件触发下游任务：
- Play 进入 OUTLINING -> 派发 outline 生成任务
- Outline Asset READY -> 检查 audit_mode，无暂停则派发 N 个 episode_script 任务（并行 group）
- Episode Script READY -> 派发 character_ref + storyboard 任务
- Shot 全部 READY -> 派发 image_gen + tts_gen 任务（并行）
- 某集所有 Asset READY -> 派发 video_compose 任务（chord 汇总）

## 审核检查点

    audit_mode=NONE: 无暂停，全自动
    audit_mode=KEY_CHECKPOINTS: 3 个暂停点（outline, episode_script, assets）
    audit_mode=EVERY_STEP: 每步都暂停

暂停时：Pipeline 状态标记为 PAUSED_AT_XXX，等待 POST /api/plays/{id}/approve/
恢复时：创建 ReviewLog(decision=APPROVED)，继续派发下游

## 重做机制

    重做触发: POST /api/plays/{id}/redo/ {granularity, target_id}
    
    granularity=SHOT:
      1. 目标 Shot 的当前 Asset 标 SUPERSEDED
      2. 递归查 AssetDependency 下游，全部标 SUPERSEDED
      3. 重新派发该 Shot 的素材生成任务
    
    granularity=SCENE:
      1. 目标 Scene 下所有 Shot 的 Asset 标 SUPERSEDED
      2. 级联失效下游
      3. 重新派发该 Scene 所有 Shot 的素材生成
    
    granularity=EPISODE:
      1. 目标 Episode 下所有 Asset 标 SUPERSEDED
      2. 从分集剧本重新开始

## 文件影响

- shortplay/celery.py (Celery app)
- shortplay/pipeline/__init__.py
- shortplay/pipeline/state_machine.py (状态定义 + 转换校验)
- shortplay/pipeline/dispatcher.py (事件驱动派发)
- shortplay/pipeline/redo.py (重做 + 级联失效)
- shortplay/pipeline/checkpoints.py (审核检查点)
- shortplay/tasks.py (Celery task 函数)
- settings.py (CELERY 配置)
- pyproject.toml (celery, redis)
