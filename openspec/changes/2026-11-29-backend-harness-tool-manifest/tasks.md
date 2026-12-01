# Tasks

## 1. 清单模型

- [x] 1.1 新增 `apps/creation/assistant/tool_manifest.py`：`ToolManifest` 不可变 dataclass
- [x] 1.2 实现 `manifest_for`、`missing_manifests`、`manifest_hash`、`manifest_payload`、`profile_names`
- [x] 1.3 单元测试：未知工具返回 `None`；hash 顺序无关且长度 64

## 2. 工具登记

- [x] 2.1 为只读工具登记：`get_play_overview`、`get_outline`、`get_episode_script`、`get_scene`、`get_shot`、`get_characters`、`get_task_status`、`pipeline_status`、`pipeline_next_steps`、`get_cost_summary`、`search_asset_library`
- [x] 2.2 为 12 个提案工具登记 `category=proposal`、`effect=write`，其中 delete 类 `risk=critical`
- [x] 2.3 为生成/审核/交互工具登记：`request_generation`、`review_episode`、`ask_user`
- [x] 2.4 为记忆/技能/灵感工具登记：4 个 memory、`list_skills`、`load_skill`、`analyze_generated_image`、`chain_tools`、`web_fetch`、3 个 inspiration
- [x] 2.5 为 story-asset 工具登记：`story_asset_*`
- [x] 2.6 覆盖率测试：`missing_manifests() == set()`

## 3. 能力 profile

- [x] 3.1 定义 `chat / script / storyboard / generation / review / admin`
- [x] 3.2 实现 `tool_specs_for(profile, specs=None)`；未知 profile 返回空集
- [x] 3.3 测试：`generation` 含 `request_generation`、不含提案写工具；`script` 含提案工具
- [x] 3.4 测试：每个 profile 都是默认工具集子集

## 4. 接线与开关

- [x] 4.1 `application/settings.py` 增加 `ENABLE_HARNESS_TOOL_PROFILES`，默认 `false`
- [x] 4.2 runner 中仅当开关开启时按 profile 过滤；默认路径零改动
- [x] 4.3 回归：开关关闭时现有 assistant 测试全绿

## 5. 文档

- [x] 5.1 在变更 delta `openspec/changes/.../specs/assistant/tool-manifest/spec.md` 记录字段与 profile 语义（归档时落到 `openspec/specs`）
- [x] 5.2 更新 `docs/API.md` 或开发文档：工具清单不是 API，但说明 profile 开关
