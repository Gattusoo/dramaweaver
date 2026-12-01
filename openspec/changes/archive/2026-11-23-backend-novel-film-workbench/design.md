# Design: 小说→成片工作台扩展

## D1 范围锚定：对标 reveric 前六项

reveric 分析结论：后端 AI 编排（队列/指纹/计费/版本/事件/Agent 生态）本项目同代占优；缺口在工作台层六项。本变更只做后端（模型+编排+API），前端在 `shortplayweb` 仓库 `frontend-creative-workbench-expansion` 消费。**不做**：3D 导演台（D4）、画布社区画廊、实时协作编辑（企业期另立）。

## D2 模型归属与一次迁移

六组新模型全部挂 Play 下（novel/canvas/directing/composition 各族），一次迁移落库，命名沿用 `shortplay_` 前缀：
- 小说族：Novel(卷)/NovelChapter(+ChapterSnapshot)/StoryAsset/EntityRelation(+RelationEvent)
- 画布族：Canvas/CanvasNode（节点引用既有 Shot/Character/Asset 用 FK+版本号，不复制数据）
- 导演台族：DirectorScene/DirectorElement/ShotDirecting
- 剪辑族：Composition/Track（六轨枚举）/Clip（parent 自引用）
- 排版：ScriptSnapshot 只读渲染不落库（导出时按 ScriptVersion 渲染），零模型

## D3 守卫复用原则（与 asset-generation-optimization 同一纪律）

所有新端点的生成触发**必须**走既有派发闸：dispatch_task 计费闸、冻结剧 4003、在跑去重、指纹复用；写类 Agent 工具产出走提案/审核闸。本变更不新建任何绕过通道——reveric 对标能力是编排广度，不是闸门放松。

## D4 导演台 2D 降级决策

reveric 3D 导演台是其 Flutter 桌面端重资产。本项目 Web 端 ROI 决策：MVP 只做 2D 布景平面（机位点/摆位/运镜路径 polyline），价值锚点是「运镜/构图数据可注入视频生成参考帧参数」——数据形状对 3D 保持开放（DirectorScene 的平面图为 JSON，未来升 3D 只加渲染不改模型）。首尾帧注入走既有 VIDEO 派发参数扩展。

## D5 剪辑复用 FFmpeg 渲染器

timeline-editing 不写新渲染器：Composition → 既有 video-composition 管线的输入扩展（轨/入出点参数化）。自动合成产物导入为工程初始态是关键路径——「自动剪辑 → 手动精修」而非「从零手工」，与本地优先单用户形态一致。导出产物落 Asset(VIDEO/RENDITION) 走既有下载端点。

## D6 改编长任务与既有 TaskRecord/事件流

novel-adaptation 编排为分块 LLM 链路（提炼场景→拆剧集→场次/对白/动作），落 TaskRecord 复用状态机/恢复/事件推送；断点续跑以块为粒度（块级幂等：块产出落库标记）。LLM 调用走 ai_gateway 多级模型选择（改编摘要用 small 档，对白生成用 medium）。

## D7 排版 Fountain 渲染

选 Fountain 而非自造格式：纯文本、工具生态成熟、diff 友好。PDF 导出经 fountain→渲染（reportlab 或 fpdf2，实施时定）。历史版本导出按 ScriptVersion 快照渲染。

## D8 实施顺序与并行性

①novel-workspace → ②novel-adaptation（强依赖①设定库）为串行主线；③script-layout、④canvas-board、⑤director-stage、⑥timeline-editing 互相独立可并行。组序即 tasks 分组序。
