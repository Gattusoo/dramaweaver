# distribution/publication-workflow Specification

## Purpose
定义发布工作流——DistributionChannel CRUD、Publication 创建/上传/平台审核状态追踪/发布成功或被拒、多渠道并行发布。

## Requirements

### Requirement: DistributionChannel CRUD

系统 SHALL 提供 DistributionChannel 的 CRUD API（/api/distribution-channels/），仅 admin 可操作。format_requirements JSON SHALL 包含 aspect_ratio、max_duration、max_title_length、supported_tags 字段。

#### Scenario: 创建抖音渠道

- **WHEN** admin 创建 DistributionChannel name="抖音", platform="douyin", format_requirements={"aspect_ratio": "9:16", "max_duration": 300}
- **THEN** DistributionChannel 创建成功

### Requirement: Publication 创建

系统 SHALL 提供 POST /api/publications/ 创建 Publication，关联 Episode 和 DistributionChannel，video_asset 指向该集 READY 状态的 VIDEO Asset。Publication status 初始为 PENDING。创建后系统 SHALL 按该渠道的格式要求对 video_asset 进行格式适配判定（见 distribution/format-adaptation），需要转码时异步生成渠道版本，不得阻塞创建请求。

#### Scenario: 创建发布记录

- **WHEN** producer 将 Episode 1 发布到抖音
- **THEN** 创建 Publication status=PENDING, episode=Episode 1, channel=抖音, video_asset 指向 READY 的 VIDEO Asset

#### Scenario: 创建时触发格式适配

- **WHEN** producer 将 Episode 1 发布到要求 720x1280 的渠道
- **THEN** 创建请求立即返回 Publication，渠道版本状态为待生成，并异步派发转码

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

### Requirement: 上传前置条件

Publication 从 PENDING 或 REJECTED 进入 UPLOADING 前，其渠道版本 SHALL 处于"已就绪"或"无需转码"状态；渠道版本待生成、生成中或失败时，系统 SHALL 拒绝该状态推进并返回原因。上传使用的视频 SHALL 为渠道版本（无需转码时为母版）。

#### Scenario: 渠道版本未就绪拒绝上传

- **WHEN** Publication 的渠道版本仍在生成中，调用方请求推进到 uploading
- **THEN** 请求被拒绝（HTTP 400），Publication 保持 PENDING，返回原因说明渠道版本未就绪

#### Scenario: 渠道版本就绪后上传

- **WHEN** 渠道版本已就绪，调用方请求推进到 uploading
- **THEN** Publication 进入 UPLOADING，上传地址为渠道版本地址
