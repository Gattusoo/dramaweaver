# Proposal: 小说→成片工作台扩展（对标 reveric 前六项能力缺口）

## Why

对标分析（2026-11-23，[looplj/reveric](https://github.com/looplj/reveric)）确认本产品后端 AI 编排能力与 reveric 同代，但缺六项创作工作台能力：①小说创作工作区（章节/大纲/设定库/实体关系）②小说→剧本改编入口 ③剧本专业排版 ④无限画布（节点式分镜/定妆/生图流）⑤导演台（布景/机位/运镜）⑥多轨剪辑（6 轨时间线/分割/字幕/导出）。本变更为六项的后端数据模型、编排管线与 API 层；前端工作台 UI 由前端仓库 `frontend-creative-workbench-expansion` 变更消费实施。

## What Changes

### 1. 小说创作工作区（reveric ①）

新模型族（归属 Play 下，novel 容器）：Novel（卷/章节树）、NovelChapter（正文+树状大纲锚点+自动保存版本快照）、StoryAsset（多维设定库：人物/势力/技能/伏笔/地点，类型化字段）、EntityRelation（角色关系及演变节点）。Agent 工具三件套（读设定/写设定/检索前文）接入既有 ToolRegistry。

### 2. 小说→剧本改编（reveric ②）

`POST /api/plays/{id}/novel/adapt/`：指定章节范围（或整卷）→ LLM 链路（提炼场景→拆分剧集→生成场次/对白/动作指示）落既有 Episode/Scene/Shot 结构。长文分块 + 章节事实提取注入（改编质量依赖①的设定库）。产出物走既有提案/审核闸（audit_mode 复用），不做静默覆盖。

### 3. 剧本专业排版（reveric ③）

ScriptSnapshot（场次/角色/对话/动作/转场五要素结构化排版渲染）+ `GET /api/plays/{id}/script/export/?format=fountain|pdf|txt`。基于既有 Episode/Scene/Shot 数据渲染，不新增编辑态（编辑仍走既有 redo/提案链路）。

### 4. 无限画布（reveric ④）

Canvas（Play 级多画布）+ CanvasNode（节点：分镜段落/角色定妆/资产引用/生图流节点；position/x,y + parent/child 边即依赖复用既有 AssetDependency 语义不另建）。节点可直接发起生成（引用既有镜头/资产派发闸），生成结果按节点锚定。`GET/POST/PATCH /api/plays/{id}/canvas/...` CRUD + 节点级生成触发。

### 5. 导演台（reveric ⑤，MVP 降级为 2D）

**不做 3D**（Web 端 ROI 决策，design D4）：DirectorScene（2D 布景平面图：机位点/角色摆位/运镜路径 polyline）+ ShotDirecting（镜头↔机位绑定、运镜指令文本、抽帧构图检查引用既有预览图）。导演台数据可作为视频生成参考帧参数（首尾帧）注入 VIDEO 派发。

### 6. 多轨剪辑（reveric ⑥）

Composition（剪辑工程：6 轨——视频/叠加/对白/音效/音乐/字幕）+ Clip（轨上片段：入出点、素材引用既有 Asset、分割父引用）。**渲染导出复用既有 FFmpeg 管线**（video-composition spec 扩展，不重写渲染器）：自动合成产物可导入为 Composition 初始态（"自动剪辑→手动精修"路径），手动编辑后重新导出。SRT 字幕轨复用既有 SRT 生成。

### 7. 单元测试

六组各独立测试模块 + 适配/排版导出 golden 样例。

## Capabilities

### Added

- `creation/novel-workspace`（小说工作区：章节/设定库/关系）
- `creation/novel-adaptation`（改编编排与提案闸）
- `production/script-layout`（专业排版与导出）→ 落 `production/script-generation` 新增 requirement 或独立 capability 按 design 定
- `production/canvas-board`（无限画布节点与生成锚定）
- `production/director-stage`（2D 导演台数据与参考帧注入）
- `production/timeline-editing`（多轨剪辑工程与 FFmpeg 导出接线）

## Impact

- 代码：新模型族（novel/canvas/directing/composition，一次迁移）、LLM 改编编排（复用 ai_gateway）、Agent 工具三件套、6 组 REST API、FFmpeg 导出扩展
- 兼容性：全部增量表+新端点，既有剧本/生成/合成/导出路径零改动；六项均 Play 级挂载不影响多租户隔离与权限模型（成员/计费闸复用）
- 边界：不做 3D 导演台、不做画布社区画廊（reveric 后两项不在本变更）、不做实时协作编辑（实时通道已有，剪辑并发编辑留企业期）
- 依赖：①②有强依赖（改编质量依赖设定库），建议同变更内按组序实施；④⑤⑥相对独立可并行
