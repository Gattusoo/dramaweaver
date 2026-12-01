# Spec Delta

## MODIFIED Requirements

### Requirement: 多语言翻译

系统 SHALL 实现 translate_subtitle Celery task，读取源语言 SubtitleTrack（status=READY）的 subtitle_data，通过 AI Gateway 调用 LLM 翻译为目标语言，创建目标语言 SubtitleTrack（source_type=TRANSLATION）。系统 SHALL 支持多语言并行翻译。翻译 SHALL 校验 LLM 返回的行数与待翻译条目数一致；不一致时 SHALL 按编号或时间戳容错匹配，前言/合并行 SHALL NOT 污染 cue 映射。超出条目数的返回行 SHALL 被丢弃，不足时缺失条目 SHALL 回退原文且 SHALL NOT 导致其他条目偏移。

#### Scenario: 翻译英文字幕

- **WHEN** zh-CN SubtitleTrack status=READY，用户请求翻译英文
- **THEN** 系统调用 LLM 翻译 subtitle_data 中的文本，创建 en-US SubtitleTrack source_type=TRANSLATION

#### Scenario: 并行翻译多语言

- **WHEN** 用户请求同时翻译 en-US 和 vi-VN
- **THEN** 系统并行派发两个翻译任务

#### Scenario: LLM 多输出前言不错位

- **WHEN** LLM 在编号翻译前输出一句前言
- **THEN** 前言被识别并丢弃，各 cue 文本与原条目一一对应

#### Scenario: 返回行数不足

- **WHEN** LLM 返回行数少于条目数
- **THEN** 缺失条目回退原文，其余条目不偏移

## ADDED Requirements

### Requirement: 字幕烧录时间轴对齐

当字幕条目数与对白镜头数不一致时，`_align_subtitles` 的 fallback 对齐 SHALL 按各条目对应 shot 的段落起点逐条偏移，SHALL NOT 仅按 `starts[0]` 整体偏移而保留各条原始 start/end。对齐后字幕时间戳 SHALL 与 xfade 压缩后的合成时间线吻合。

#### Scenario: 条目数与镜头数不等时不错位

- **WHEN** 字幕条目数 ≠ 对白镜头数（如某对白镜头 IMAGE 未 READY 致段缺失）
- **THEN** 烧录字幕各条落在对应 shot 段落的正确时间戳上
