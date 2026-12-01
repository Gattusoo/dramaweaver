# Spec Delta

## MODIFIED Requirements

### Requirement: 图像生成（IP-Adapter 参考图）

系统 SHALL 实现 generate_image Celery task，读取 Shot.visual_prompt 和 Shot 对应对白角色的 Character.reference_image，通过 AI Gateway 调用 ImageAdapter.generate（prompt=visual_prompt, ref_images=[reference_image]）。产出写入 IMAGE Asset（Shot 级）。系统 SHALL 根据 AgentConfig.style_params 中的 aspect_ratio 设置图片尺寸（9:16 竖屏）。当适配器返回图像字节并由系统存储时，系统 SHALL 在入库前校验字节可解码为图像并将宽高写入 Asset 元数据；不可解码时任务 SHALL 失败，SHALL NOT 产出 READY 的 IMAGE Asset。

#### Scenario: 带角色参考图生成场景图

- **WHEN** Shot 1 的 storyboard READY，角色"霸总"的定妆照已生成
- **THEN** generate_image 调用 ImageAdapter，prompt="霸总在办公室近景", ref_images=[霸总定妆照 URL]，产出 IMAGE Asset

#### Scenario: 图像字节不可解码

- **WHEN** ImageAdapter 只返回图像字节且内容无法解码
- **THEN** 生成任务标记为 FAILED，不产出 READY 的 IMAGE Asset

### Requirement: TTS 语音合成

系统 SHALL 实现 generate_tts Celery task，读取 Shot.dialogue 和 Shot.dialogue_character 的 VoiceProfile.voice_id，通过 AI Gateway 调用 TTSAdapter.synthesize。产出写入 AUDIO Asset（Shot 级）。对白为空的 Shot 不生成音频。当适配器返回音频字节时，系统 SHALL 在入库前用 ffprobe 校验字节可解码且含音轨，并以探测时长作为 metadata 中的 duration（不信任适配器自报时长），同时记录媒体元数据；不可解码时任务 SHALL 失败，SHALL NOT 产出 READY 的 AUDIO Asset。

#### Scenario: 合成对白语音

- **WHEN** Shot 1 的对白为"你以为你还能逃吗"，角色声线为 cosy_male_01
- **THEN** generate_tts 调用 TTSAdapter，产出 AUDIO Asset，duration 记录在 metadata 中

#### Scenario: 时长以探测为准

- **WHEN** TTSAdapter 返回 2.0 秒的音频字节，但自报 duration_seconds=5
- **THEN** AUDIO Asset 的 metadata.duration_seconds 约为 2.0

#### Scenario: 音频字节不可解码

- **WHEN** TTSAdapter 返回的音频字节无法解码
- **THEN** 生成任务标记为 FAILED，不产出 READY 的 AUDIO Asset
