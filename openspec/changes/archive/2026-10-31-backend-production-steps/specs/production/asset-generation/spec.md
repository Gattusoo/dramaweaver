# Spec Delta

## Purpose

定义生产链路第 5 步——素材生成（图像、语音、BGM），通过 AI Gateway 调用 ImageAdapter/TTSAdapter，或从 AssetLibrary 选择 BGM。

## ADDED Requirements

### Requirement: 图像生成（IP-Adapter 参考图）

系统 SHALL 实现 generate_image Celery task，读取 Shot.visual_prompt 和 Shot 对应对白角色的 Character.reference_image，通过 AI Gateway 调用 ImageAdapter.generate（prompt=visual_prompt, ref_images=[reference_image]）。产出写入 IMAGE Asset（Shot 级）。系统 SHALL 根据 AgentConfig.style_params 中的 aspect_ratio 设置图片尺寸（9:16 竖屏）。

#### Scenario: 带角色参考图生成场景图

- **WHEN** Shot 1 的 storyboard READY，角色"霸总"的定妆照已生成
- **THEN** generate_image 调用 ImageAdapter，prompt="霸总在办公室近景", ref_images=[霸总定妆照 URL]，产出 IMAGE Asset

### Requirement: TTS 语音合成

系统 SHALL 实现 generate_tts Celery task，读取 Shot.dialogue 和 Shot.dialogue_character 的 VoiceProfile.voice_id，通过 AI Gateway 调用 TTSAdapter.synthesize。产出写入 AUDIO Asset（Shot 级）。对白为空的 Shot 不生成音频。

#### Scenario: 合成对白语音

- **WHEN** Shot 1 的对白为"你以为你还能逃吗"，角色声线为 cosy_male_01
- **THEN** generate_tts 调用 TTSAdapter，产出 AUDIO Asset，duration 记录在 metadata 中

### Requirement: BGM 选择

系统 SHALL 实现 select_bgm 逻辑，从 AssetLibrary 查询 asset_type=BGM 且 metadata.mood 匹配 Episode 情绪标签的记录。匹配到则创建 BGM Asset（Episode 级），artifact_url 指向 AssetLibrary.file_url。未匹配到时 SHALL 通过 LLM 生成 BGM 描述再调用音频生成模型（可选）。

#### Scenario: 从公共库匹配 BGM

- **WHEN** Episode 1 的 mood 为"紧张"
- **THEN** select_bgm 从 AssetLibrary 查 BGM mood="trending_drama"，匹配后创建 BGM Asset

### Requirement: 素材并行生成

系统 SHALL 对同一 Shot 的 image_gen 和 tts_gen 任务并行派发（Celery group）。不同 Shot 之间的素材生成也并行。系统 SHALL 在所有 Shot 的素材就绪后才触发视频合成。

#### Scenario: Shot 间并行

- **WHEN** Scene 1 有 3 个 Shot，storyboard 全部 READY
- **THEN** 3 个 Shot 的 image_gen + tts_gen 共 6 个任务并行执行
