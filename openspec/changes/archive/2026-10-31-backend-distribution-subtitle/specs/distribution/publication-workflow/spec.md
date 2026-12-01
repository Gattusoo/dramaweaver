# Spec Delta

## Purpose

定义发布工作流——DistributionChannel CRUD、Publication 创建/上传/平台审核状态追踪/发布成功或被拒、多渠道并行发布。

## ADDED Requirements

### Requirement: DistributionChannel CRUD

系统 SHALL 提供 DistributionChannel 的 CRUD API（/api/distribution-channels/），仅 admin 可操作。format_requirements JSON SHALL 包含 aspect_ratio、max_duration、max_title_length、supported_tags 字段。

#### Scenario: 创建抖音渠道

- **WHEN** admin 创建 DistributionChannel name="抖音", platform="douyin", format_requirements={"aspect_ratio": "9:16", "max_duration": 300}
- **THEN** DistributionChannel 创建成功

### Requirement: Publication 创建

系统 SHALL 提供 POST /api/publications/ 创建 Publication，关联 Episode 和 DistributionChannel，video_asset 指向该集 READY 状态的 VIDEO Asset。Publication status 初始为 PENDING。

#### Scenario: 创建发布记录

- **WHEN** producer 将 Episode 1 发布到抖音
- **THEN** 创建 Publication status=PENDING, episode=Episode 1, channel=抖音, video_asset 指向 READY 的 VIDEO Asset

### Requirement: 发布状态流转

系统 SHALL 管理 Publication 状态流转：PENDING -> UPLOADING -> REVIEWING -> PUBLISHED 或 REJECTED。上传视频后 status 变为 UPLOADING，平台接收后变为 REVIEWING，平台审核通过变为 PUBLISHED（记录 platform_video_id 和 platform_url），审核拒绝变为 REJECTED（记录 reject_reason）。

#### Scenario: 发布成功

- **WHEN** 抖音平台审核通过并上线
- **THEN** Publication status 变为 PUBLISHED, platform_video_id 和 platform_url 填入, published_at 记录

#### Scenario: 发布被拒

- **WHEN** 抖音平台审核拒绝
- **THEN** Publication status 变为 REJECTED, reject_reason 填入拒绝原因

### Requirement: 多渠道并行发布

系统 SHALL 支持同一 Episode 同时发布到多个渠道，每个渠道一条 Publication 记录。Publication 的 (episode, channel) 组合唯一。

#### Scenario: 同时发布到抖音和快手

- **WHEN** producer 将 Episode 1 同时发布到抖音和快手
- **THEN** 创建 2 条 Publication 记录，各自独立追踪状态
