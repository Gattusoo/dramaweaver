# production/preview-render Specification

## Purpose
定义整集快速预览渲染：以低分辨率与最快编码档位复用母版合成逻辑生成草稿成片，作为独立的 PREVIEW 产出物供素材审核点使用，不改变剧集与短剧的流水线状态、不触发发布。

## Requirements

### Requirement: 快速预览渲染

系统 SHALL 支持以低分辨率（默认母版尺寸的 1/3，可通过 style_params.preview_scale 配置）与最快编码档位渲染整集预览，供素材审核使用。预览 SHALL 使用与母版相同的时间轴、转场、混音、字幕、调色与水印逻辑，保证与母版观感一致；预览 SHALL 使用软件编码，不启用硬件编码。预览 SHALL 作为独立的 PREVIEW 产出物保存，SHALL NOT 更新剧集的成片地址、封面与时长，SHALL NOT 推进剧集或短剧的流水线状态，SHALL NOT 触发发布。系统 SHALL 提供接口为指定剧集触发预览渲染，该接口要求写权限；同一剧集已有进行中的预览任务时 SHALL 拒绝重复请求。

#### Scenario: 渲染预览

- **WHEN** producer 在 ASSETS 审核点对 Episode 1 请求预览
- **THEN** 产出 PREVIEW 产出物，分辨率为母版的约 1/3，Episode 状态与 video_url 不变

#### Scenario: 预览不触发流水线

- **WHEN** 预览渲染完成
- **THEN** 不派发发布任务，短剧状态不变

#### Scenario: 拒绝重复预览

- **WHEN** Episode 1 已有进行中的预览任务，再次请求预览
- **THEN** 接口返回 400

#### Scenario: 无写权限

- **WHEN** viewer 请求预览
- **THEN** 接口返回 403

### Requirement: 生成成本按时长计价

TTS 与 VIDEO 的生成成本估算 SHALL 按实际时长（秒）计价（单价 × Σ 对白时长 或资产时长），SHALL NOT 按镜头/资产**个数**计价。估算结果 SHALL 足以正确触发 `requires_confirm` 安全阈值（¥1.00），不因个数≈时长而系统性低估。

#### Scenario: 多对白镜头 TTS 不低估

- **WHEN** redo_scene 含 5 个 ~10s 对白镜头
- **THEN** TTS 估算 ≈ 单价 × 50s，而非单价 × 5；≥ ¥1.00 时标 requires_confirm
