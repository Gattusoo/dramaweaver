# production/asset-generation Specification

## Purpose
定义生产链路第 5 步——素材生成（图像、语音、BGM），通过 AI Gateway 调用 ImageAdapter/TTSAdapter，或从 AssetLibrary 选择 BGM。

## Requirements

### Requirement: 图像生成（IP-Adapter 参考图）

系统 SHALL 实现 generate_image 任务，读取 Shot.visual_prompt 和 Shot 对应对白角色的 Character.reference_image，通过 AI Gateway 调用 ImageAdapter.generate（prompt=visual_prompt, ref_images=[reference_image]）。产出写入 IMAGE Asset（Shot 级）。有效画面参数 SHALL 按“任务显式参数 > Play.gen_params > AgentConfig.style_params > 系统默认”的优先级解析：Play.gen_params.aspect_ratio 覆盖配方 aspect_ratio，Play.gen_params.style 映射到配方已支持的风格/调色配置。系统 SHALL 在任务记录和 Asset 生成规格中记录最终有效参数；缺省时保持既有行为。尚未支持的 create_type/duration/count SHALL 明示为保留字段，不得静默宣称已影响生成。当适配器返回图像字节并由系统存储时，系统 SHALL 在入库前校验字节可解码为图像并将宽高写入 Asset 元数据；不可解码时任务 SHALL 失败，SHALL NOT 产出 READY 的 IMAGE Asset。

#### Scenario: 带角色参考图生成场景图

- **WHEN** Shot 1 的 storyboard READY，角色"霸总"的定妆照已生成
- **THEN** generate_image 调用 ImageAdapter，prompt="霸总在办公室近景", ref_images=[霸总定妆照 URL]，产出 IMAGE Asset

#### Scenario: 短剧画面比例覆盖配方

- **WHEN** Play.gen_params.aspect_ratio="16:9"，配方 style_params.aspect_ratio="9:16"
- **THEN** 图片请求和最终视频画布使用 16:9，Asset 记录该有效比例，其他未覆盖配置不变

#### Scenario: 短剧风格进入有效生成参数

- **WHEN** Play.gen_params.style 对应配方已支持的风格配置
- **THEN** 图像/视频生成使用该风格参数并记录实际映射，不只保存展示字段

#### Scenario: 保留参数尚未支持

- **WHEN** 请求携带 create_type/duration/count，但对应能力未实现
- **THEN** 响应或任务元数据标明其未参与生成，不静默返回虚假的应用成功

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

### Requirement: 资产低分辨率预览生成

系统 SHALL 支持对单个镜头派发低分辨率预览图生成：请求 SHALL 要求剧内写权限，派发 SHALL 复用既有生成任务通道（计费闸、在跑去重、冻结剧拒绝全部生效）并带预览标记。预览任务 SHALL 以低分辨率参数调用图像适配器，产出 SHALL 写入独立的预览资产行——该行 SHALL NOT 挂镜头或角色外键、SHALL NOT 进入镜头版本链、SHALL NOT 改变当前主图指针、SHALL NOT 被合成任务取用、SHALL NOT 参与影响预检与下游派发。同一镜头已有进行中的预览任务时系统 SHALL 拒绝重复请求。该能力 SHALL 受独立开关控制，关闭时预览端点不可用。预览产出 SHALL 标明其指向的镜头，供用户确认画面方向后再决定正式重做。

#### Scenario: 预览派发

- **WHEN** 有写权限的成员对镜头 1 请求预览生成
- **THEN** 派发带预览标记的图片生成任务，任务以低分辨率参数调用适配器

#### Scenario: 预览行不污染主链

- **WHEN** 预览生成完成产出预览资产行
- **THEN** 镜头既有图片资产版本链、当前主图指针与合成可用图均不变

#### Scenario: 重复预览拒绝

- **WHEN** 镜头 1 的预览任务进行中，再次请求预览
- **THEN** 返回 409 不重复派发

#### Scenario: 只读成员拒绝

- **WHEN** 只读成员请求预览生成
- **THEN** 返回 403

#### Scenario: 开关关闭

- **WHEN** 预览开关关闭时请求预览生成
- **THEN** 端点不可用，既有生成路径零变化

### Requirement: 批量生成编排

系统 SHALL 支持按场景或分集批量派发素材生成：请求 SHALL 要求剧内写权限，系统 SHALL 对目标范围内每个镜头的每种素材类型逐一执行既有守卫（已就绪跳过、在跑任务去重、无对白不派配音、计费闸逐任务判定），全部守卫通过的 SHALL 正常派发，被任一守卫拦下的 SHALL 在响应中按镜头与原因明示。批量 SHALL NOT 合并多次生成为单次供应商调用，SHALL NOT 默认作废既有就绪资产。冻结短剧 SHALL 拒绝批量请求。响应 SHALL 给出已派发、已就绪跳过、被拦三类清单与汇总计数。

#### Scenario: 批量派发三桶

- **WHEN** 对含 3 镜头的场景请求批量生成（图片+配音），其中镜头 1 图片已就绪、镜头 2 无对白
- **THEN** 派发镜头 1 配音与镜头 2/3 图片，响应明示镜头 1 图片已就绪跳过、镜头 2 配音因无对白跳过

#### Scenario: 计费闸逐任务判定

- **WHEN** 批量生成进行中某镜头的任务被计费闸拒绝
- **THEN** 其余任务照常派发，被拒镜头在响应中按计费闸原因明示

#### Scenario: 冻结剧拒绝

- **WHEN** 对已冻结短剧请求批量生成
- **THEN** 请求被拒绝且不派发任何任务

#### Scenario: 只读成员拒绝

- **WHEN** 只读成员请求批量生成
- **THEN** 返回 403
