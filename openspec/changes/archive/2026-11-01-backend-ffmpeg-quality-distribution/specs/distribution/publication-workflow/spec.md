# Spec Delta

## MODIFIED Requirements

### Requirement: Publication 创建

系统 SHALL 提供 POST /api/publications/ 创建 Publication，关联 Episode 和 DistributionChannel，video_asset 指向该集 READY 状态的 VIDEO Asset。Publication status 初始为 PENDING。创建后系统 SHALL 按该渠道的格式要求对 video_asset 进行格式适配判定（见 distribution/format-adaptation），需要转码时异步生成渠道版本，不得阻塞创建请求。

#### Scenario: 创建发布记录

- **WHEN** producer 将 Episode 1 发布到抖音
- **THEN** 创建 Publication status=PENDING, episode=Episode 1, channel=抖音, video_asset 指向 READY 的 VIDEO Asset

#### Scenario: 创建时触发格式适配

- **WHEN** producer 将 Episode 1 发布到要求 720x1280 的渠道
- **THEN** 创建请求立即返回 Publication，渠道版本状态为待生成，并异步派发转码

## ADDED Requirements

### Requirement: 上传前置条件

Publication 从 PENDING 或 REJECTED 进入 UPLOADING 前，其渠道版本 SHALL 处于"已就绪"或"无需转码"状态；渠道版本待生成、生成中或失败时，系统 SHALL 拒绝该状态推进并返回原因。上传使用的视频 SHALL 为渠道版本（无需转码时为母版）。

#### Scenario: 渠道版本未就绪拒绝上传

- **WHEN** Publication 的渠道版本仍在生成中，调用方请求推进到 uploading
- **THEN** 请求被拒绝（HTTP 400），Publication 保持 PENDING，返回原因说明渠道版本未就绪

#### Scenario: 渠道版本就绪后上传

- **WHEN** 渠道版本已就绪，调用方请求推进到 uploading
- **THEN** Publication 进入 UPLOADING，上传地址为渠道版本地址
