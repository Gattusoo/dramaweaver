# Design

## Overview

7 步生产链路的具体实现。每一步是一个 Celery task，通过 AI Gateway 调用 AI 模型，产出写入 Asset，由 Pipeline Engine 驱动流转。

## 7 步流程

    Step 1: 大纲生成 (LLM)
      输入: 用户主题 + 集数 + 风格
      Gateway: LLMAdapter.generate(system=outline_template, prompt=用户输入)
      输出: OUTLINE Asset (Play 级)
      审核: KEY_CHECKPOINTS / EVERY_STEP 时暂停

    Step 2: 分集剧本 (LLM, 并行)
      输入: 大纲 + 角色设定 + 前几集上下文
      Gateway: LLMAdapter.generate(system=episode_template, prompt=大纲+角色)
      输出: EPISODE_SCRIPT Asset (Episode 级)
      并行: 10 集并行 (Celery group)

    Step 3: 角色定妆照 (IMAGE, IP-Adapter)
      输入: 角色 appearance_prompt
      Gateway: ImageAdapter.generate(prompt=appearance_prompt, ref_images=[])
      输出: CHARACTER_REF Asset (Character 级)
      后续: Character.reference_image FK 更新

    Step 4: 分镜拆解 (LLM 结构化输出)
      输入: 场景描述 + 对白
      Gateway: LLMAdapter.generate(system=storyboard_template, response_format=json)
      输出: Shot 列表 + STORYBOARD Asset (Shot 级)
      结构: [{shot_number, shot_type, visual_prompt, dialogue, ...}]

    Step 5a: 图像生成 (IMAGE, IP-Adapter)
      输入: visual_prompt + 角色定妆照
      Gateway: ImageAdapter.generate(prompt=visual_prompt, ref_images=[角色定妆照])
      输出: IMAGE Asset (Shot 级)

    Step 5b: TTS (TTS)
      输入: 对白文本 + 角色声线 voice_id
      Gateway: TTSAdapter.synthesize(text=dialogue, voice_id=character.voice_profile.voice_id)
      输出: AUDIO Asset (Shot 级)

    Step 5c: BGM 选择
      输入: Episode 的 mood 标签
      来源: AssetLibrary 查 asset_type=BGM, metadata.mood 匹配
      输出: BGM Asset (Episode 级)

    Step 6: 视频合成 (FFmpeg)
      输入: 某集所有 Shot 的 IMAGE + AUDIO + BGM
      流程:
        6a. 图像动态化 (Ken Burns 推拉 或 图生视频)
        6b. 音画对齐 (语音 + BGM + 画面时间轴)
        6c. 拼接 + 字幕 + 转场 + 片头片尾
      输出: VIDEO Asset (Episode 级, .mp4 9:16)

    Step 7: 发布触发
      调用 distribution-subtitle 的 API 创建 Publication 记录

## 图像动态化策略

    默认: Ken Burns 效果 (FFmpeg zoompan 滤镜)
      - 成本低, 不需要额外 AI 调用
      - 适合简单场景

    可选: 图生视频 (VideoAdapter)
      - 调用可灵/海蝶 API
      - 效果更好但成本高
      - 由 AgentConfig.video_model 决定是否启用

## 文件影响

- shortplay/production/__init__.py
- shortplay/production/script.py (Step 1-4: 大纲/剧本/定妆照/分镜)
- shortplay/production/assets.py (Step 5: 图像/TTS/BGM)
- shortplay/production/video.py (Step 6: 视频合成)
- shortplay/production/publish.py (Step 7: 发布触发)
- shortplay/tasks.py (Celery task 函数, 调用 production 模块)
- pyproject.toml (ffmpeg-python, Pillow)
- settings.py (FFmpeg 路径, OSS 配置)
