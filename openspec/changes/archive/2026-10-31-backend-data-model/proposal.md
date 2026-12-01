# Proposal

## Why

AI短剧生成智能体平台需要一个完整的数据层来支撑剧本生产、AI 调用、任务调度、素材管理和发布分发等全部业务。当前项目仅有空的 Django 脚手架，无任何数据模型。数据模型是整个后端 6 个 change 的基础，必须先行建立。

## What Changes

- 新增 15 个核心实体模型，覆盖完整生产链路的数据需求
- 建立 Play → Episode → Scene → Shot 四级树形结构
- 建立 Asset 统一产出物模型，支持版本追踪（superseded 不删）和树形依赖追踪（AssetDependency）
- 建立 AI 配置体系：AIProvider → AIModel，AgentConfig 含 A+B 混合降级链字段
- 建立任务追踪体系：TaskRecord（Celery 任务记录）、ReviewLog（人工审核）、CostRecord（费用明细）
- 建立角色一致性支持：Character 实体含定妆照引用和声线绑定
- 建立发布分发体系：SubtitleTrack（多语言字幕）、DistributionChannel、Publication
- 建立 AssetLibrary 公共素材库（跨 Play 共享的 BGM / 转场 / 片头片尾）
- 配置 Django REST Framework 基础（序列化器骨架、ViewSet 骨架、URL 路由）
- 生成数据库迁移文件
- 配置 djangorestframework 依赖

## Capabilities

### New Capabilities

- `data-model/play-structure`: 短剧生产树形结构——Play、Episode、Scene、Shot 实体及其层级关系，Character 角色实体（含定妆照、声线绑定），VoiceProfile 声线配置
- `data-model/asset-lifecycle`: 产出物生命周期——Asset 统一产出物（7种类型 + 5种状态 + 版本号），AssetDependency 依赖追踪（M2M 自引用 + 关系类型），AssetLibrary 公共素材库，superseded 旧版本保留策略，current_asset 外键指向当前生效版本
- `data-model/ai-config`: AI 配置体系——AIProvider（含限流/熔断参数）、AIModel（含能力描述/成本配置）、AgentConfig 智能体配方（主模型 FK + failover JSON 降级链 + prompt 模板 + 风格参数 + 默认行为参数）
- `data-model/operations`: 运营追踪——TaskRecord（Celery 任务记录 + 7种任务类型 + 6种状态）、ReviewLog（人工审核记录）、CostRecord（费用明细 + 用量快照）、SubtitleTrack（多语言字幕）、DistributionChannel（发布渠道配置）、Publication（发布记录）

### Modified Capabilities

无（全新项目，无现有 specs）

## Impact

- **代码**: `shortplay/models.py`（全部实体模型）、`shortplay/serializers.py`（序列化器骨架）、`shortplay/views.py`（ViewSet 骨架）、`shortplay/urls.py`（路由）、`shortplay/admin.py`（Admin 注册）
- **配置**: `pyproject.toml`（新增 djangorestframework 依赖）、`shortplaygenerating/settings.py`（INSTALLED_APPS 加 rest_framework）
- **迁移**: `shortplay/migrations/` 新增迁移文件
- **依赖**: djangorestframework
- **后续 change 依赖**: 此 change 是 backend-auth-permissions、backend-ai-gateway、backend-pipeline-engine 等所有后续 change 的前提
