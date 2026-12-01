# Tasks

## 1. 依赖与配置

- [x] 1.1 添加 ffmpeg-python, Pillow 到 pyproject.toml
- [x] 1.2 settings.py 配置 FFmpeg 路径、OSS/COS 存储配置
- [x] 1.3 uv sync 安装依赖

## 2. Step 1 - 大纲生成

- [x] 2.1 实现 generate_outline Celery task
- [x] 2.2 从 AgentConfig.prompt_templates 读取 outline_system 模板
- [x] 2.3 通过 AI Gateway 调用 LLMAdapter.generate
- [x] 2.4 产出写入 OUTLINE Asset (Play 级, version=1, status=READY)
- [x] 2.5 更新 Play status 为 OUTLINING -> SCRIPTING

## 3. Step 2 - 分集剧本生成

- [x] 3.1 实现 generate_episode_script Celery task
- [x] 3.2 读取大纲 + 角色设定 + 前几集上下文作为 prompt
- [x] 3.3 通过 AI Gateway 调用 LLMAdapter
- [x] 3.4 解析 LLM 输出为场景列表（创建 Scene 记录）
- [x] 3.5 产出写入 EPISODE_SCRIPT Asset (Episode 级)
- [x] 3.6 使用 Celery group 并行 10 集

## 4. Step 3 - 角色定妆照生成

- [x] 4.1 实现 generate_character_ref Celery task
- [x] 4.2 读取 Character.appearance_prompt
- [x] 4.3 通过 AI Gateway 调用 ImageAdapter.generate (无参考图)
- [x] 4.4 产出写入 CHARACTER_REF Asset (Character 级)
- [x] 4.5 更新 Character.reference_image FK

## 5. Step 4 - 分镜拆解

- [x] 5.1 实现 generate_storyboard Celery task
- [x] 5.2 读取场景描述 + 对白作为 prompt
- [x] 5.3 通过 AI Gateway 调用 LLMAdapter (response_format=json)
- [x] 5.4 解析结构化输出为 Shot 列表（创建 Shot 记录）
- [x] 5.5 产出写入 STORYBOARD Asset (Shot 级)

## 6. Step 5 - 素材生成

- [x] 6.1 实现 generate_image Celery task
- [x] 6.2 读取 Shot.visual_prompt + Character.reference_image
- [x] 6.3 通过 AI Gateway 调用 ImageAdapter.generate (带参考图)
- [x] 6.4 产出写入 IMAGE Asset (Shot 级)
- [x] 6.5 实现 generate_tts Celery task
- [x] 6.6 读取 Shot.dialogue + Character.voice_profile.voice_id
- [x] 6.7 通过 AI Gateway 调用 TTSAdapter.synthesize
- [x] 6.8 产出写入 AUDIO Asset (Shot 级)
- [x] 6.9 实现 select_bgm 逻辑
- [x] 6.10 从 AssetLibrary 按 mood 匹配 BGM
- [x] 6.11 产出写入 BGM Asset (Episode 级)

## 7. Step 6 - 视频合成

- [x] 7.1 实现 compose_video Celery task
- [x] 7.2 实现图像动态化（Ken Burns zoompan 滤镜）
- [x] 7.3 实现图生视频可选路径（VideoAdapter 调用 + 轮询）
- [x] 7.4 实现音画时间轴对齐（语音 + BGM 混音）
- [x] 7.5 实现片段拼接
- [x] 7.6 实现字幕叠加
- [x] 7.7 实现转场效果
- [x] 7.8 实现片头片尾
- [x] 7.9 上传成品到 OSS/COS
- [x] 7.10 产出写入 VIDEO Asset (Episode 级)
- [x] 7.11 更新 Episode.video_url 和 Episode.duration_seconds

## 8. Step 7 - 发布触发

- [x] 8.1 实现 trigger_publish 逻辑
- [x] 8.2 调用 Publication 创建 API
- [x] 8.3 更新 Play status 为 PUBLISHED

## 9. 验证

- [x] 9.1 测试大纲生成（LLM 调用 + Asset 创建）
- [x] 9.2 测试分集剧本并行生成
- [x] 9.3 测试角色定妆照生成
- [x] 9.4 测试分镜拆解（结构化输出解析）
- [x] 9.5 测试图像生成（带参考图）
- [x] 9.6 测试 TTS 合成
- [x] 9.7 测试视频合成（FFmpeg 全流程）
- [x] 9.8 测试完整 7 步链路端到端

## 依赖关系

- 前置: backend-data-model, backend-auth-permissions, backend-ai-gateway, backend-pipeline-engine
- 后续: backend-distribution-subtitle
