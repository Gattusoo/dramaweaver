# Tasks: 小说→成片工作台扩展

## 1. 小说创作工作区（novel-workspace）—— 2026-11-23 实施完成

- [x] 1.1 模型：Novel/NovelChapter/ChapterSnapshot（卷章树+自动版本快照，一次迁移）→ 迁移 0025；快照在 model.save 内自动产生（正文变化时），保留量 `NOVEL_SNAPSHOT_KEEP` 默认 20
- [x] 1.2 模型：StoryAsset（五类设定库，类型化字段校验）+ Character 绑定 → `STORY_ASSET_SCHEMAS` 五类型 allowed/required 全集；仅 PERSON 可绑角色
- [x] 1.3 模型：EntityRelation/RelationEvent（关系图谱+按章节区间查询）→ 时点过滤在 graph action（起始章≤N 且未终止或终止章≥N，事件截到≤N）
- [x] 1.4 REST：卷章树 CRUD + 章节版本列表/回看 + 大纲锚点 → 6 ViewSet 注册（novels/novel-volumes/novel-chapters/chapter-snapshots/story-assets/entity-relations）；软删+restore+include_deleted；缺省序号在序列化器 to_internal_value 补（绕 UniqueTogetherValidator 隐式 required）；`_resolve_play` 补 novel/volume 父链
- [x] 1.5 REST：设定库 CRUD（剧内读写权限隔离）+ 关系图谱查询 → PlayScopedViewSet 复用（_PARENT_KEYS 各族配置；viewer 403/非成员 404）
- [x] 1.6 Agent 工具三件套：读设定/写设定（走提案闸）/检索前文 → `story_asset_read`/`story_asset_search_chapters`/`story_asset_propose`；新增提案 kind `STORY_ASSET`（迁移 0026），stale 判定（update 目标被删/同名已存在）+ apply 落 StoryAsset；工具 schema validate 支持 `additionalProperties: true` 自由键透传
- [x] 1.7 单元测试：novel-workspace 组（树/快照/绑定/关系过滤/权限/提案闸）→ test_novel_workspace.py 19 用例全绿；关联回归 assistant+trust+proposal_tree+toolset 150 用例（1 处工具计数断言更新 29→32）

## 2. 小说→剧本改编（novel-adaptation）—— 2026-11-23 实施完成

- [x] 2.1 TaskRecord 适配：改编任务类型+分块状态落库（断点续跑标记）→ TaskType.NOVEL_ADAPT（迁移 0027）+ 计费闸 ai 槽位 + local worker 注册表（_TASK_FUNCS）接线；块产出落 `output_summary.blocks`（键 "起-止"），恢复时跳过已完成块
- [x] 2.2 编排链路：分块摘要→提炼场景→拆分剧集→场次/对白/动作生成（LLM 多档接线）→ `pipeline/novel_adaptation.py`（CHUNK_SIZE=6000 分块、前块摘要连贯、`story_context` 出场人物设定注入）+ worker `adapt_novel`（块级幂等落库：每块完成即写 output_summary）；LLM 走既有 `_gateway`（付费检查点/重试韧性继承）
- [x] 2.3 改编提案闸：audit_mode 复用、已有剧集保护（禁止静默覆盖）→ 产出一律 EPISODE_SCRIPT 提案（payload.adapt）；`stale_reason` 对 adapt payload 跳过文本版本比对（改编非对既有文本编辑）；`_apply_adapt`：范围内已有场景且无 `confirm_overwrite` 拒绝，确认后按 episode_start 落 Episode/Scene/Shot（visual_prompt/dialogue/action_note）；不静默写结构
- [x] 2.4 事件推送：改编进度事件（复用既有事件流）→ `novel_adapt_progress`（块粒度）+ `novel_adapt_done` 推到本剧最近 5 个助手会话；进度状态轮询走既有 TaskRecord 端点
- [x] 2.5 端点：POST /api/plays/{id}/novel/adapt/ + 进度查询 + 断点续跑 → 两个 action（edit 权限/冻结 4003/在跑 409/无小说 400；resume 他剧记录 404——play 过滤在查询层）；进度查询复用 task-records detail 不新增端点
- [x] 2.6 单元测试：novel-adaptation 组（分块/设定注入/覆盖保护/断点/冻结剧）→ test_novel_adaptation.py 12 用例全绿；关联回归 novel_workspace+proposal_tree+local_worker 96 用例全绿

## 3. 剧本专业排版（script-layout）—— 2026-11-23 实施完成

- [x] 3.1 Fountain 渲染器：五要素结构化（场次/角色/对话/动作/转场）→ `pipeline/script_layout.py`（`render_fountain`/`render_plain_text`/`render_pdf`/`snapshot_scenes`）；场景标题 EXT/INT 前缀大写、角色行大写、动作优先 action_note 视觉描述兜底、CUT TO: 转场；零新模型（排版只读渲染不落库）
- [x] 3.2 导出：fountain/txt/pdf + 按历史 ScriptVersion 版本导出 → `scenes_for_export`（version 给定走快照 scenes dict，否则当前结构）；pdf 走 fpdf2 2.9（新轻依赖，纯 Python 无系统依赖；CJK 字体探测系统 TTF 缺失回退拉丁）
- [x] 3.3 端点：GET /api/plays/{id}/script/export/（读权限）→ action `script_export`（episode_id 必填、fmt 三格式、script_version_id 历史版、文件流不包 JSON 信封与 download.py 一致）；**格式参数名用 `fmt`**（`format` 是 DRF 保留字被内容协商吞成 404）
- [x] 3.4 单元测试：golden 样例断言 + 版本导出 + 权限 → test_script_layout.py 10 用例全绿（fountain 五要素 golden/txt 排版/pdf %PDF 头/快照 dict 形状/文件流形态/跨剧 404/历史版不混入当前结构）；回归 asset_generation_optimization 27 + api_conventions 10 全绿

## 4. 无限画布（canvas-board）—— 2026-11-23 实施完成

- [x] 4.1 模型：Canvas/CanvasNode（四类节点+坐标+父子边，复用 AssetDependency 语义）→ 迁移 0028；节点 FK 引用既有对象不复制数据（scene/character/asset 三锚）；parent 仅布局层级（数据依赖在 AssetDependency 不另建）
- [x] 4.2 REST：画布/节点 CRUD（读成员可看/写成员可改/非成员 404）→ CanvasViewSet/CanvasNodeViewSet 注册（canvases/canvas-nodes）；锚与类型匹配校验（分镜段落→场景、定妆→角色、资产引用/生图流→资产）+ 跨画布父拒绝；`_resolve_play` 补 canvas 父链（无 scene 锚节点的 play 解析）
- [x] 4.3 节点生成触发：走既有派发闸（计费/冻结/去重/指纹）+ 预览路径；生图流节点版本序列 → `POST /api/canvas-nodes/{id}/generate/`（SCENE_BLOCK 逐镜头 dispatch_image_and_tts / CHARACTER_STYLING 无定妆才派 / IMAGE_FLOW 锚镜头 / ASSET_REF 400）；skipped 明示 already_ready|in_progress
- [x] 4.4 生成结果锚定：资产按节点锚定、节点展示最新产物 → versions 序列化字段（锚位置六元组版本链全版本新→旧，含 SUPERSEDED，上限 50）
- [x] 4.5 单元测试：canvas-board 组（节点 CRUD/闸复用/版本序列/权限）→ test_canvas_board.py 12 用例全绿（CRUD/锚校验/跨画布父/坐标持久化/版本序列/生成三桶/冻结 4003/viewer 403/非成员 404）；回归 novel 两组+asset_opt+api_conventions 68 用例全绿

## 5. 导演台 2D（director-stage）—— 2026-11-23 实施完成

- [x] 5.1 模型：DirectorScene/DirectorElement/ShotDirecting（机位/摆位/运镜/绑定）→ 迁移 0029；三类元素（CAMERA 含朝向角/PLACEMENT 引 Character/CAMERA_MOVE polyline+运镜指令文本）；ground_plan JSON 存尺寸网格（design D4：2D MVP、形状对 3D 开放）；ShotDirecting OneToOne 镜头 + composition_notes 构图标注 + reference_frames（first/last）；describe() 生成视角文本（数值 %g 归一——DB 回读 5.0 与内存 5 渲染一致）
- [x] 5.2 REST：导演台 CRUD + 镜头绑定 + 构图检查标注 → 3 ViewSet（director-scenes/director-elements/shot-directing）；元素锚校验（摆位须引角色/仅摆位可引角色/polyline 仅运镜且 [[x,y],...] 形状/跨剧 scene 400）；绑定校验（camera 槽须 CAMERA 类型/同剧/OneToOne 二绑 400）；`POST /api/shot-directing/{id}/composition-check/`（notes 列表，append true 追加 false 覆盖）；`_resolve_play` 补 director scene 父链 + shot 分支（ShotDirecting 对象级权限依赖）
- [x] 5.3 参考帧注入：VIDEO 派发参数扩展（首尾帧/参考图，走既有视频闸）→ 注入点 `_video_segment`（tasks.py）：镜头有绑定时 camera_description 注入 prompt 参数、reference_frames.last 注入 last_frame_image（first 即 image_url 本身不重复传）；gateway kwargs→adapter parameters 透传链既有（Hailuo/Kling 读 parameters["prompt"]）；**零守卫新增**——调用仍在 `_gateway().call("VIDEO",...)` 内，计费/熔断/降级 Ken Burns 全不变
- [x] 5.4 单元测试：director-stage 组（绑定/注入/闸复用/权限）→ test_director_stage.py 14 用例全绿（CRUD/锚校验/绑定类型匹配/OneToOne/构图标注两档/注入三态（无绑定不注入/全注入/仅机位）/viewer 403/非成员空列表+跨剧 400）；回归 novel 四组 53 + assistant/production/local_worker 87 + generation_spec/preview_redo/asset_opt 68 全绿

## 6. 多轨剪辑（timeline-editing）—— 2026-11-24 实施完成

- [x] 6.1 模型：Composition/Track(六轨)/Clip（入出点+资产版本引用+分割父链）→ 迁移 0030（含 TaskType.TIMELINE_EXPORT 追加）；TrackKind 六轨枚举；Track 每工程每类唯一（uq 约束）；Clip 入出点/时间线起点/asset 任意版本/parent 分割父链/text 字幕手工文本；`split_at(offset)` 模型方法（左段改写右段新建，均挂 parent）
- [x] 6.2 REST：剪辑工程 CRUD + 片段分割/排序/字幕轨 → 3 ViewSet（compositions/tracks/clips）；字幕轨 asset/手工文本二选一、其他轨必引素材、跨轨父拒绝、出点≥入点；`POST /api/compositions/{id}/clips/split/`（两段父链完整+同轨后续序顺延）；`POST /api/clips/{id}/switch-version/`（六元组位置匹配才可换、父链保留）；`_resolve_play` 补 composition/track 父链；**坑**：viewer POST 建轨时序列化器校验先于 perform_create 守卫跑出 400——validate_composition 内按 method 补 can_write（非安全方法抛 PermissionDenied 403）
- [x] 6.3 自动合成导入：既有合成产物一键生成工程初始态 → `POST /api/compositions/import/`（episode_id 取最新 READY VIDEO；幂等：同来源重复导入返回既有工程）；pipeline/timeline.py `import_composition`：六轨一次铺满，metadata.timeline 按 shot 上轨（视频=镜头 IMAGE/对白=镜头 AUDIO/字幕=对白文本条目/音乐=BGM），片头片尾轨外素材不上轨；冻结 4003
- [x] 6.4 手动精修导出：FFmpeg 管线轨参数扩展，产物落 Asset 体系 → worker `export_composition`（_TASK_FUNCS/TASK_NAME_MAP/_SLOT_KINDS render 槽位全接线）；`export_input_specs` 复用 `_download`/`_cover` 原语（-ss/-t 入出点裁剪）；渲染复用 `_write_filtergraph`/`_filter_script_args`/`_encode_with_fallback`/`_verify_output`/`_render_subtitle_ass`（design D5：不重写渲染器）；产物落 Asset(VIDEO) edited_from_composition 溯源
- [x] 6.5 导出前校验：空引用/越界/已删资产阻断+明细 → `validate_composition`（empty_reference/asset_unavailable（含 SUPERSEDED/FAILED）/out_of_bounds 三码+明细列表）；view 层导出前阻断 400 + **worker 侧再校验一次**（派发后改坏不产出坏片）
- [x] 6.6 单元测试：timeline-editing 组（导入/分割/版本切换/校验/导出 mock）→ test_timeline_editing.py 14 用例全绿（六轨唯一/字幕轨文本/分割父链+序顺延/版本切换六元组校验+父链保留/导入初始态+幂等/三阻断明细/在跑去重 409/冻结 4003/viewer 403/worker 二次校验）；回归 director+canvas+novel_workspace 45 + assistant+local_worker 77 + billing_wiring+quota_gates 32 全绿

## 7. 收尾

- [x] 7.1 docs/API.md 六组端点补全 + 前端消费清单 → 导演台 2D / 多轨剪辑两节新增（组 1-4 此前已补）；前端消费清单二至五期六条（排版导出 fmt 参数名/React Flow 节流保存/导演台 polyline 渲染/六轨轨道面+分割+版本切换/problems 明细定位/导入幂等入口）
- [x] 7.2 全量回归 + openspec validate --strict → 变更 validate --strict ✓；全量回归 apps.creation **1512 用例 OK**（1285s）；`openspec validate --all` 的 11 失败均为**归档遗留 Purpose 占位警告**（strict 升格），与本次变更无关，非 strict 全通过
