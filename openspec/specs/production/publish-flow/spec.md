# production/publish-flow Specification

## Purpose
定义生产链路第 7 步——发布触发：在全部分集合成完成后创建发布记录并进入发布流程，衔接渠道格式适配与发布工作流，并在所有分集均已发布时将短剧状态推进为已发布。

## Requirements

### Requirement: 发布触发

系统 SHALL 在 Play 下所有 Episode 的 VIDEO Asset status 变为 READY 且 Play status 为 COMPLETED 时，提供 POST /api/plays/{id}/publish/ 端点触发发布。发布触发后为每个 Episode 创建 Publication 记录（关联 DistributionChannel），由 distribution-subtitle change 的 Publication 工作流处理后续上传和平台对接。

#### Scenario: 触发全剧发布

- **WHEN** 10 集 Play 全部 COMPLETED，producer 调用 POST /api/plays/{id}/publish/ 指定抖音渠道
- **THEN** 为每集创建 Publication（episode + channel=抖音），Play status 变为 PUBLISHED

#### Scenario: 未完成不可发布

- **WHEN** Play 有 2 集未 COMPLETED，producer 尝试发布
- **THEN** 系统返回 400 错误，提示有未完成的集
