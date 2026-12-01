# creation/novel-adaptation Specification

## Purpose
定义小说→剧本改编编排：长篇按块分块（块级幂等、断点续跑）、前块摘要保连贯、出场人物设定注入，LLM 产出结构化剧集后一律落 EPISODE_SCRIPT 提案（已有剧集覆盖保护），应用后创建 Episode/Scene/Shot 并回写章节改编引用计数。

## Requirements

### Requirement: 章节→剧本改编编排

系统 SHALL 提供改编端点：指定章节范围（单章/多章/整卷）后编排 LLM 链路——提炼场景→拆分剧集→生成场次、对白与动作指示，产出落既有 Episode/Scene/Shot 结构。长文本 SHALL 分块处理并携带前块摘要保证连贯。改编产出 SHALL 走既有提案/审核闸（audit_mode 复用），SHALL NOT 静默覆盖已有剧集；目标剧集已有内容时 SHALL 生成到新版本或要求显式确认。

#### Scenario: 整卷改编

- **WHEN** 对 10 章范围发起改编，审计模式为关键检查点
- **THEN** 产出剧集提案，作者在检查点确认后落库

#### Scenario: 设定库注入

- **WHEN** 改编章节涉及已入库的人物设定
- **THEN** 改编提示词携带该人物设定字段，产出对白与人物设定一致

#### Scenario: 已有剧集保护

- **WHEN** 改编目标剧集已存在内容且未显式确认覆盖
- **THEN** 拒绝静默覆盖并要求确认

### Requirement: 改编进度与断点续跑

改编为长任务 SHALL 落 TaskRecord（复用既有任务队列与状态机），SHALL 支持分块断点续跑：失败块重试不重跑已完成块。改编过程 SHALL 通过既有事件流向前端推送进度事件。

#### Scenario: 分块断点

- **WHEN** 改编进行到第 4 块失败
- **THEN** 重试仅从第 4 块继续，前 3 块产出保留
