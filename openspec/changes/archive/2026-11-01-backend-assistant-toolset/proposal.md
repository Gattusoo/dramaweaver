# Proposal

## Why

创作助手 V1（archive `2026-11-01-backend-play-assistant`）只有 6 个只读工具和 4 个"改字段"提案工具。对照 2026-11 GitHub 上星标最高的开源短剧 agent，基本工具集覆盖的范围明显更大：

| 项目 | 星标 | 与工具集相关的做法 |
|---|---|---|
| HBAI-Ltd/Toonflow-app | 20k | askUser 提问卡片、assetOperator 素材库（读写带 revision 防覆盖）、memory 长期记忆（save 必须带最近 read 的 revision）、ffmpeg、canvas、subAgent |
| eternityspring/shuohao-skills | 5.8k | 大纲 → 角色设定（character bible）→ 场景/道具设定 → 剧本 → 走位 → 分镜，角色参考图独立生成 |
| dramaclaw/dramaclaw | 6.7k | 结构化导入、资产库与跨集身份一致性、分镜首帧、配音合成导出、任务中心（取消/重试/断点续跑，入队前校验前置条件）；工具策略默认 manual_confirm |
| zenstory-ai/drama-skills | 3.6k | 11 个阶段技能：原著分析、故事开发、分集剧本、资产决策、图片/视频提示词、分镜、**确认后**生产、剪辑、审查 |
| Stonewuu/ai-fusion-video | 1.7k | 面向 LLM 的工具按领域分组：project / script / storyboard / asset / generation；分镜工具可插入、删除镜头；generation 工具查询模型能力；统一 ToolResourceAccessGuard 校验归属 |
| VanGong1999/juben | 0.2k | 40+ agent，含逻辑一致性检查、多维评估、人物小传与关系网络 |

归纳出的**基本工具类别**：

1. 项目与剧本结构查询（概览、剧本、场景、镜头详情）
2. 剧本 / 分镜的结构化编辑：不只改字段，还要能**插入、删除镜头，新增场景**
3. 角色设定（character bible）：查询与修改外貌、性格，保证跨镜头一致
4. 素材库检索：角色、场景、音效参考
5. 生成任务：重新生成图片 / 配音 / 预览，**消耗算力前必须经用户确认**
6. 审查：结构完整性与一致性检查
7. 向用户提问：信息不足时用结构化问题而不是猜测
8. 长期记忆：跨会话保存用户确认过的偏好，写入需带版本号防覆盖

我们的 V1 只覆盖了第 1 类和第 2 类中的"改字段"。

## What Changes

- **结构化提案**：新增 `SHOT_CREATE`（在场景内插入镜头，后续镜头顺延编号）、`SHOT_DELETE`（删除镜头，其素材标记失效后保留历史）、`SCENE_CREATE`（在分集末尾新增场景）；`propose_shot_edit` 增加对白角色、景别、预估时长、音效字段
- **角色设定**：`get_characters`、`propose_character_edit`、`propose_character_create`（新增 `CHARACTER_EDIT` / `CHARACTER_CREATE` 提案）
- **素材库检索**：`search_asset_library`（只读，遵循现有公共 / 私有可见性）
- **生成请求**：`request_generation` 生成 `GENERATION` 提案（重做镜头素材、重做场景、生成预览），用户 apply 时才派发任务；提案附预计任务数
- **审查**：`review_episode` 做确定性检查（缺画面描述、对白无角色、对白角色不在角色表、时长与对白字数不符、镜头缺素材、角色缺定妆照或声线、空场景、单集总时长），返回问题清单
- **向用户提问**：`ask_user` 发出结构化问题（文本 / 单选 / 多选），本轮随即结束，等待用户回复
- **长期记忆**：短剧级 `AssistantMemory`（Markdown + revision），`memory_read` / `memory_save`；保存必须带最近读取的 revision，冲突时拒绝；用户可通过 API 查看、编辑
- **镜头详情**：`get_shot` 返回字段与各类素材的生成状态

## Non-goals

- 联网搜索、网页抓取、浏览器、代码沙箱、MCP、子 agent：引入外部不可信内容与新的安全面，V2 不做
- 删除场景：影响面过大（级联全部镜头与素材），继续在界面中手工操作
- 直接调用生成模型或修改素材文件：生成仍走流水线任务，agent 只能提出请求
- 图片 / 视频提示词改写的专用工具：`visual_prompt` 已可通过 `propose_shot_edit` 修改

## Capabilities

### New Capabilities

- `assistant/review`：确定性剧本与素材审查
- `assistant/memory`：短剧级长期记忆

### Modified Capabilities

- `assistant/proposal`：新增结构化、角色、生成三类提案；删除类提案的应用语义
- `assistant/session`：工具集扩展；`ask_user` 结束本轮并等待用户

## Impact

- **代码**：`shortplay/assistant/`（tools、proposals、runner、新增 review.py、memory 相关视图）、`shortplay/urls.py`
- **数据模型**：`AssistantProposal.kind` 新增 6 个取值；`target_scene` / `target_shot` 改为 `SET_NULL`（删除镜头时提案记录不能被级联删除）；新增 `target_character` 外键；新增 `AssistantMemory`；一次迁移
- **前端**：新提案类型的卡片、`question` 事件与回答表单、记忆查看编辑（另一个会话负责 shortplayweb，需同步）
- **依赖**：无新增
