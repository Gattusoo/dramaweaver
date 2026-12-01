# Tasks

> 对应主升级计划 `2026-11-11-agent-maturity-upgrade` Phase 2.4（2.4.1 提案树 / 2.4.2 多方案 / 2.4.3 版本分支）。前端对比面板在 `shortplayweb/openspec`。

## 1. 提案树（2.4.1）

- [x] 1.1 `AssistantProposal` 加 `parent` / `alternative_group` / `alternative_label` + 迁移
- [x] 1.2 提案树查询（祖先链 / 子提案 / 同组备选）
- [x] 1.3 方案对比 API（保持请求顺序、跨剧拒绝、payload 差异）
- [x] 1.4 方案选择：应用选中，其余备选 STALE

## 2. 多方案生成（2.4.2）

- [x] 2.1 `propose_multiple` 工具 + `variants.py`
- [x] 2.2 风格参数四轴（pacing/tone/structure/ending）
- [x] 2.3 多样性保证：相似度 ≥0.7 重试一次，仍重复则丢弃
- [x] 2.4 同组备选并存（`stale_siblings=False`），组外旧提案仍失效
- [x] 2.5 `ENABLE_MULTI_PROPOSAL` 开关

## 3. 剧本版本分支（2.4.3）

- [x] 3.1 `ScriptVersion` / `CharacterVersion` 模型 + 迁移
- [x] 3.2 版本快照与分支创建（继承父版本内容）
- [x] 3.3 结构化版本对比（正文行级 + 场景字段级）
- [x] 3.4 三方合并与冲突解决（未解决冲突 409）
- [x] 3.5 角色版本记录 + 受影响资产
- [x] 3.6 版本管理 API（列表/创建/分支/对比/合并）与角色版本 API

## 4. 验证

- [x] 4.1 单元测试：提案树、并存/失效、对比、风格归一、多样性、版本/分支/对比/合并、角色版本
- [x] 4.2 集成测试：工具 propose_multiple、版本 API 权限与冲突
- [x] 4.3 回归：全量后端测试通过；`openspec validate` 通过
