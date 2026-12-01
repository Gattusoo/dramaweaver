# Tasks

## 1. 数据模型

- [x] 1.1 `ProposalKind` 新增 SHOT_CREATE / SHOT_DELETE / SCENE_CREATE / CHARACTER_EDIT / CHARACTER_CREATE / GENERATION；`target_scene`、`target_shot` 改 SET_NULL；新增 `target_character`（SET_NULL）、`result`（JSON）；新增 `AssistantMemory`；生成迁移；验证：`makemigrations --check` 无遗漏，既有助手测试通过
- [x] 1.2 校验器支持 `number` 与 `["integer", "null"]` 类型列表；验证：单测 null 与浮点数通过、字符串拒绝

## 2. 查询工具（D8）

- [x] 2.1 `get_shot`：字段 + IMAGE / AUDIO / STORYBOARD 最新版本与状态 + 音效；验证：单测跨剧 shot_id 返回未找到
- [x] 2.2 `get_characters`：字段、定妆照、声线、出场镜头数；验证：单测
- [x] 2.3 `search_asset_library`：按名称 / 类型检索，公共 + 本人私有，最多 20 条；验证：单测他人私有素材不返回

## 3. 镜头与角色提案（D2-D3）

- [x] 3.1 `propose_shot_edit` 扩字段 `dialogue_character_id / shot_type / duration_estimate / sound_effects`；验证：单测他剧角色被拒、音效非法条目被丢弃、apply 后字段写入
- [x] 3.2 `propose_character_edit` / `propose_character_create`：重名检查、快照、受影响资产；验证：单测重名被拒
- [x] 3.3 apply 角色提案：写字段、ReviewLog(CHARACTER_REF)；redo 派发 CHARACTER_REF 任务并失效旧定妆照；验证：单测

## 4. 结构提案（D1）

- [x] 4.1 `propose_shot_insert` / apply：倒序顺延编号、创建镜头与分镜资产、不派发；验证：单测 1,2,3 插在 1 后 → 新镜头为 2，原 2,3 变 3,4
- [x] 4.2 `propose_shot_delete` / apply：素材 SUPERSEDED 后删除、正序前移编号、提案记录保留；redo → 400；验证：单测
- [x] 4.3 `propose_scene_create` / apply：追加到末尾；redo 派发分镜任务；验证：单测
- [x] 4.4 结构过期判定：有序 id 列表变化即 STALE；验证：单测手工新增镜头后 apply 返回 409

## 5. 生成请求（D4）

- [x] 5.1 `request_generation`：redo_shot / redo_scene / preview_episode，预计任务数；验证：单测场景 3 镜头 2 对白 → 5
- [x] 5.2 apply：派发任务、写 `result.task_record_ids`；重做受状态门禁，预览不受门禁但同集进行中预览 409；redo=true → 400；验证：单测

## 6. 审查（D5）

- [x] 6.1 `assistant/review.py` 的 `review_episode` 与 9 类检查；验证：单测每类问题各一例，字段齐全的分集返回空清单
- [x] 6.2 注册为 `review_episode` 工具；验证：单测

## 7. 提问与记忆（D6-D7）

- [x] 7.1 `ask_user` 工具 + runner：发 question 事件、本轮以 awaiting_user 结束、不再调用模型；验证：mock gateway 单测
- [x] 7.2 `AssistantMemory` + `memory_read` / `memory_save`（revision 冲突拒绝）；验证：单测跨会话读取、旧 revision 被拒
- [x] 7.3 `GET/PUT /api/assistant/memories/{play_id}/`：成员可读、写权限可写、冲突 409；验证：API 测试
- [x] 7.4 system prompt 补充记忆、提问、生成请求的使用规则；验证：单测默认 prompt 含相应规则

## 8. 集成与规范

- [x] 8.1 docs/API.md 更新助手章节
- [x] 8.2 全量测试通过：`uv run python manage.py test shortplay`；验证：0 失败
- [x] 8.3 `openspec validate backend-assistant-toolset --strict`；验证：通过
- [x] 8.4 同步前端会话新增的提案类型、question 事件与记忆接口；更新记忆进度条目
