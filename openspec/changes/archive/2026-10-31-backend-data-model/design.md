# Design

## Overview

本 change 建立短剧生成平台的完整数据层。15 个实体模型覆盖从生产树形结构、产出物生命周期、AI 配置到运营追踪的全部数据需求。所有后续 change 均依赖本 change。

## 实体关系图

`
User -1:N-> Play -1:N-> Episode -1:N-> Scene -1:N-> Shot
               |           |                         | N:1
               |1:N        |1:N                      v
               v           v                   +-------------+
         AgentConfig  SubtitleTrack             |  Character  |
               |           |                    |  +定妆照     |
               |N:1        |1:N                 +------+------+
        +------+           v                           |1:N
        v              Publication                    v
   +----------+            |N:1                 +----------+
   | AIModel  |1:N     +---v----+               |  Asset   |<-M:N-> Asset
   +----+-----+        |Channel |               | (产出物)  |  (depends_on)
        |1:N           +--------+               +-----+----+
        v                                            |1:1
   AIProvider                                        v
        |1:N                                   +-----------+
        v                                        |TaskRecord |--1:1-> CostRecord
   VoiceProfile                                  +-----------+

     +-------------+
     | AssetLibrary |  (独立于 Play)
     +-------------+
`

## 关键设计决策

### 1. Asset 单表 + asset_type 区分

所有 AI 产出使用统一 Asset 表，通过 asset_type 字段区分类型（OUTLINE / EPISODE_SCRIPT / STORYBOARD / CHARACTER_REF / IMAGE / AUDIO / BGM / VIDEO / SUBTITLE）。

**理由**: 依赖追踪（AssetDependency M2M self-ref）需要统一表才能跨类型级联。分表会导致跨表 M2M 复杂化。字段冗余（如 OUTLINE 不需要 shot FK）用 null FK 容忍。

### 2. 版本管理: SUPERSEDED + current_asset FK

重做时不删旧版本，标记 status=SUPERSEDED。同时在 Shot / Scene / Episode 上维护 current_*_asset FK 指向当前生效版本。

**理由**: 方案 A（查 MAX(version) WHERE status != SUPERSEDED）每次查询需聚合，慢。方案 B（current FK）查询 O(1)，写入时额外更新 FK。生产链路读取频繁、写入低频，方案 B 更优。

### 3. AssetDependency M2M 自引用

通过中间表 AssetDependency（upstream FK + downstream FK + relation_type）记录 Asset 间依赖。重做时递归级联失效下游。

**理由**: 树形依赖追踪必须支持自引用 M2M。relation_type 记录依赖语义（SCRIPT_TO_STORYBOARD 等）便于分类查询和调试。

### 4. Play status 与 Episode status 独立

Play 有自己的 status（DRAFT -> OUTLINING -> ... -> PUBLISHED），Episode 也有独立 status。Play status 是各 Episode status 的汇总。10 集可各处于不同 pipeline 阶段。

**理由**: 状态机是 per-episode 的，不是 per-play 的。Play status 给用户一个整体进度视图，Episode status 是实际驱动任务派发的状态。

### 5. AgentConfig A+B 混合降级链

AgentConfig 存配方级 failover JSON 字段（方案 A），为 null 时 fallback 到全局 AIProvider.priority（方案 B）。

**理由**: 高端配方需要精确控制降级链（只用贵模型），普通配方用全局 priority 即可。混合方案兼顾灵活性和配置简便。

### 6. 级联删除策略

- Play 删除 -> CASCADE Episode, Scene, Shot, Character, Asset
- Episode 删除 -> CASCADE Scene, Shot
- Scene 删除 -> CASCADE Shot
- AIProvider 删除 -> CASCADE AIModel；AIModel 被 AgentConfig 引用时 SET_NULL
- Asset 删除 -> AssetDependency 中引用该 Asset 的记录级联删除

### 7. DRF 序列化器与 ViewSet 骨架

本 change 提供所有实体的 ModelSerializer 和 ViewSet 骨架，但仅包含基础 CRUD。业务逻辑（如状态机转换、降级链解析、任务派发）在后续 change 中实现。

### 8. 数据库索引

- Play: (created_by, status), (agent_config)
- Episode: (play, episode_number) unique_together
- Scene: (episode, scene_number) unique_together
- Shot: (scene, shot_number) unique_together
- Asset: (play, episode, scene, shot, asset_type, version) 联合索引
- AssetDependency: (upstream, downstream) unique_together
- TaskRecord: (play, status), (celery_task_id)
- CostRecord: (play, provider, model)
- SubtitleTrack: (episode, language) unique_together
- Publication: (episode, channel) unique_together
- Character: (play, name)

## 技术栈

- Django 5.2（已有）
- djangorestframework（新增依赖）
- SQLite（开发期，后续可切 PostgreSQL）
- Python 3.11+（已有）

## 文件影响

- shortplay/models.py - 全部 15 个实体模型 + AssetDependency 中间表
- shortplay/serializers.py - 序列化器骨架（新增文件）
- shortplay/views.py - ViewSet 骨架
- shortplay/urls.py - DRF Router 路由
- shortplay/admin.py - Admin 注册
- shortplay/migrations/ - 迁移文件
- pyproject.toml - 新增 djangorestframework
- shortplaygenerating/settings.py - INSTALLED_APPS 加 rest_framework
