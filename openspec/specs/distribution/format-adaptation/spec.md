# distribution/format-adaptation Specification

## Purpose
定义渠道格式适配：依据 DistributionChannel.format_requirements 判定单集母版视频是否满足渠道要求，不满足时生成渠道专用版本，并管理渠道版本的状态，作为发布上传的前置条件。

## Requirements

### Requirement: 渠道格式要求约定

DistributionChannel.format_requirements SHALL 支持以下可选键：resolution（"宽x高"）、aspect_ratio（"宽:高"）、fps、max_bitrate_kbps、max_size_mb、loudness_lufs、max_duration（秒）。未提供的键 SHALL 视为不限制。键值格式非法时系统 SHALL 拒绝保存该渠道并返回字段错误。

#### Scenario: 合法格式要求

- **WHEN** admin 创建渠道 format_requirements={"resolution": "720x1280", "max_size_mb": 100, "loudness_lufs": -14}
- **THEN** 渠道创建成功

#### Scenario: 非法格式要求

- **WHEN** admin 创建渠道 format_requirements={"resolution": "abc"}
- **THEN** 返回 400 且指出 resolution 格式错误

### Requirement: 适配判定

系统 SHALL 以母版 VIDEO Asset 的媒体元数据对比渠道格式要求。渠道未设置任何限制，或所有限制均满足时，渠道版本状态 SHALL 为"无需转码"，上传使用母版。任一限制不满足时渠道版本状态 SHALL 为"待生成"并派发转码。母版时长超过 max_duration 时系统 SHALL NOT 自动裁剪，渠道版本状态 SHALL 为"失败"并说明原因。渠道设置了限制但母版缺少媒体元数据时，系统 SHALL 视为需要转码（转码时重新探测母版）。尚未做过适配判定的 Publication（如本能力上线前创建的记录）在推进上传时 SHALL 先完成判定。

#### Scenario: 母版满足要求

- **WHEN** 母版为 1080x1920、30fps、45MB，渠道要求 max_size_mb=100 且无其他限制
- **THEN** 渠道版本状态为无需转码，上传地址为母版地址

#### Scenario: 分辨率不满足

- **WHEN** 母版为 1080x1920，渠道要求 resolution=720x1280
- **THEN** 渠道版本状态为待生成，派发转码任务

#### Scenario: 时长超限

- **WHEN** 母版时长 320 秒，渠道 max_duration=300
- **THEN** 渠道版本状态为失败，原因说明时长超过渠道限制，不生成裁剪版本

### Requirement: 渠道版本生成

系统 SHALL 由母版一次转码生成渠道版本，输出 SHALL 满足渠道的分辨率、帧率、码率上限、体积上限与响度目标。目标宽高比与母版相同时 SHALL 等比缩放；不同时 SHALL 将完整画面等比置于目标画幅中央，空白区域以母版画面的模糊放大填充，不得裁掉主体画面也不得使用纯黑边。指定 max_size_mb 时系统 SHALL 依据时长计算视频码率上限（扣除音频码率并保留安全余量）；所需码率低于可接受下限时 SHALL 标记失败而非产出低质量视频。指定 loudness_lufs 时系统 SHALL 将整体响度归一到该目标（误差不超过 1 LU）。生成完成后系统 SHALL 校验输出满足全部限制，任一不满足时 SHALL 标记失败。渠道版本 SHALL 上传 OSS 并记录地址与媒体元数据。

#### Scenario: 缩放到渠道分辨率

- **WHEN** 母版 1080x1920，渠道要求 resolution=720x1280
- **THEN** 渠道版本为 720x1280，状态为已就绪，记录渠道版本地址

#### Scenario: 不同宽高比模糊填充

- **WHEN** 母版 9:16，渠道要求 aspect_ratio=16:9、resolution=1920x1080
- **THEN** 渠道版本为 1920x1080，完整竖屏画面居中，左右以模糊画面填充，无纯黑边

#### Scenario: 体积上限

- **WHEN** 母版 60 秒、120MB，渠道 max_size_mb=50
- **THEN** 渠道版本文件不超过 50MB

#### Scenario: 体积上限无法满足

- **WHEN** 母版 300 秒，渠道 max_size_mb=5
- **THEN** 渠道版本状态为失败，原因说明所需码率过低

#### Scenario: 响度目标

- **WHEN** 渠道要求 loudness_lufs=-14
- **THEN** 渠道版本整体响度在 -15 至 -13 LUFS 之间

### Requirement: 渠道版本状态

每个 Publication SHALL 记录渠道版本状态：待生成、生成中、已就绪、无需转码、失败；失败时 SHALL 记录原因。系统 SHALL 提供 POST /api/publications/{id}/rendition/ 重新执行适配判定与生成，仅对该短剧有写权限的用户可调用；渠道版本生成中时重复请求 SHALL 被拒绝。Publication 的 API 表示 SHALL 包含渠道版本状态、地址与失败原因。

#### Scenario: 失败后重新生成

- **WHEN** 渠道版本状态为失败，producer 调用 POST /api/publications/{id}/rendition/
- **THEN** 重新执行适配判定，满足条件时状态变为待生成并派发转码

#### Scenario: 生成中重复请求

- **WHEN** 渠道版本状态为生成中，再次调用重新生成
- **THEN** 返回 400，不重复派发

#### Scenario: 无权限重新生成

- **WHEN** 被授权的 viewer 调用重新生成
- **THEN** 返回 403
