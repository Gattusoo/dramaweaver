# Tasks

## 1. 项目依赖与配置

- [x] 1.1 在 pyproject.toml 中添加 djangorestframework 依赖
- [x] 1.2 在 settings.py 的 INSTALLED_APPS 中添加 rest_framework
- [x] 1.3 运行 uv sync 安装依赖
- [x] 1.4 验证 Django + DRF 启动正常（python manage.py check）

## 2. 生产树形结构模型 (play-structure)

- [x] 2.1 定义 Play 模型（title, synopsis, genre, total_episodes, status, audit_mode, redo_granularity, consistency_mode, agent_config FK, created_by FK, thumbnail_url, 时间戳）
- [x] 2.2 定义 Episode 模型（play FK CASCADE, episode_number, title, synopsis, status, duration_seconds, video_url, 时间戳）+ unique_together(play, episode_number)
- [x] 2.3 定义 Scene 模型（episode FK CASCADE, scene_number, location, time_of_day, description, mood, status, 时间戳）+ unique_together(episode, scene_number)
- [x] 2.4 定义 Shot 模型（scene FK CASCADE, shot_number, shot_type, visual_prompt, dialogue, dialogue_character FK, action_note, emotion_tag, duration_estimate, status, 时间戳）+ unique_together(scene, shot_number)
- [x] 2.5 定义 Character 模型（play FK CASCADE, name, role, description, appearance_prompt, reference_image FK Asset null, voice_profile FK null, lora_model_id null, 时间戳）
- [x] 2.6 定义 VoiceProfile 模型（name, gender, provider FK, voice_id, parameters JSON, preview_url, 时间戳）
- [x] 2.7 在 Shot 上添加 current_image_asset / current_audio_asset FK 指向 Asset（null, on_delete=SET_NULL）

## 3. 产出物生命周期模型 (asset-lifecycle)

- [x] 3.1 定义 Asset 模型（play FK CASCADE, episode FK SET_NULL, scene FK SET_NULL, shot FK SET_NULL, character FK SET_NULL, asset_type, version, status, artifact_url, thumbnail_url, metadata JSON, ai_provider FK null, ai_model, prompt, parameters JSON, cost, depends_on M2M self, 时间戳）
- [x] 3.2 定义 AssetDependency 中间表（upstream FK, downstream FK, relation_type）+ unique_together(upstream, downstream)
- [x] 3.3 定义 AssetLibrary 模型（name, asset_type, file_url, thumbnail_url, metadata JSON, is_public, owner FK User null, 时间戳）
- [x] 3.4 在 Episode 上添加 current_video_asset FK 指向 Asset（null, on_delete=SET_NULL）
- [x] 3.5 添加 Asset 联合索引 (play, episode, scene, shot, asset_type, version)

## 4. AI 配置体系模型 (ai-config)

- [x] 4.1 定义 AIProvider 模型（name, provider_type, base_url, api_key_encrypted, is_active, priority, rate_limit JSON, timeout_seconds, retry_count, 时间戳）
- [x] 4.2 定义 AIModel 模型（provider FK CASCADE, model_name, display_name, model_type, capabilities JSON, cost_config JSON, is_active, 时间戳）
- [x] 4.3 定义 AgentConfig 模型（name, description, llm_model FK, tts_model FK, image_model FK, video_model FK null, llm_failover JSON null, tts_failover JSON null, image_failover JSON null, video_failover JSON null, retry_count, retry_backoff JSON, fallback_on_limit bool, default_audit_mode, default_redo_granularity, consistency_mode, prompt_templates JSON, style_params JSON, is_template bool, created_by FK, 时间戳）

## 5. 运营追踪模型 (operations)

- [x] 5.1 定义 TaskRecord 模型（play FK CASCADE, episode FK null, scene FK null, shot FK null, asset FK null, task_type, celery_task_id, status, ai_provider FK null, ai_model null, input_summary JSON, output_summary JSON, error_message, retry_count, cost, started_at, completed_at, 时间戳）
- [x] 5.2 定义 ReviewLog 模型（play FK CASCADE, review_point, episode FK null, reviewer FK, decision, comment, modifications JSON, 时间戳）
- [x] 5.3 定义 CostRecord 模型（play FK CASCADE, task_record FK SET_NULL, provider FK, model, provider_type, usage JSON, unit_cost Decimal, total_cost Decimal, currency, 时间戳）+ 索引(play, provider, model)
- [x] 5.4 定义 SubtitleTrack 模型（episode FK CASCADE, language, source_type, status, asset FK null, subtitle_data JSON, review_count, 时间戳）+ unique_together(episode, language)
- [x] 5.5 定义 DistributionChannel 模型（name, platform, api_config JSON, format_requirements JSON, is_active, 时间戳）
- [x] 5.6 定义 Publication 模型（episode FK CASCADE, channel FK CASCADE, status, video_asset FK, subtitle_track FK null, title, description, tags JSON, cover_url, platform_video_id, platform_url, reject_reason, published_at, 时间戳）+ unique_together(episode, channel)

## 6. 序列化器骨架

- [x] 6.1 创建 shortplay/serializers.py
- [x] 6.2 为所有 15 个实体 + AssetDependency 创建 ModelSerializer
- [x] 6.3 AssetSerializer 包含 depends_on 嵌套展示
- [x] 6.4 AgentConfigSerializer 包含 failover_chain 可读写

## 7. ViewSet 与路由骨架

- [x] 7.1 重写 shortplay/views.py，为所有实体创建 ModelViewSet（基础 CRUD）
- [x] 7.2 重写 shortplay/urls.py，使用 DRF DefaultRouter 注册所有 ViewSet
- [x] 7.3 在 shortplaygenerating/urls.py 中 include shortplay urls

## 8. Admin 注册

- [x] 8.1 在 shortplay/admin.py 中注册所有模型
- [x] 8.2 为 Play 和 AgentConfig 添加 list_display / list_filter / search_fields

## 9. 迁移与验证

- [x] 9.1 运行 python manage.py makemigrations shortplay
- [x] 9.2 运行 python manage.py migrate
- [x] 9.3 运行 python manage.py check 验证无错误
- [x] 9.4 启动开发服务器 python manage.py runserver，访问 /api/ 验证 DRF 根路由可浏览
- [x] 9.5 在 Admin 中验证所有模型可创建记录

## 依赖关系

- 本 change 无前置依赖（全新项目起点）
- 本 change 是 backend-auth-permissions / backend-ai-gateway / backend-pipeline-engine / backend-production-steps / backend-distribution-subtitle 的前置依赖
