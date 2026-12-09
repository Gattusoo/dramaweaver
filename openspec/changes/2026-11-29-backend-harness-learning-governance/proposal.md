# Proposal: Harness 学习治理（技能候选 / 版本 / 审核）

> ❄️ **冻结待重审（2026-12-07）**：MVP 期间不实施本变更任何任务；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后按「成片贡献导向」裁决 keep/重写/废弃。见 D-032。注意：本变更与 P2-1 存在显式环形依赖，重评时需一并拆解。

> 父计划：Agent Harness 跨领域改造（P2-2）。依赖 P0-2 RunSpec、P2-1 SkillPackage。

## Why

当前学习链路（`apps/creation/assistant/learning.py` + 技能库）是“经验 → 技能”的自增强，但缺少治理：

- 学到的技能可能**自动注入**，用户无感知。
- 技能没有版本，改坏后无法回滚。
- 没有候选/审核，低质量或注入内容会污染后续运行。
- RunSpec 只记录技能快照，无法定位“当时用的是哪一版”。
- 学习来源（反思、反馈、人工）没有证据链，无法追责。

## What Changes

### 1. 技能候选 `SkillCandidate`

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | PK | — |
| `name` | str | 候选技能名 |
| `description` | str | 一句话描述 |
| `content` | text | 提示词/流程正文 |
| `source` | str | `reflection / feedback / manual / import` |
| `evidence` | JSON | 来源 run_id、消息 id、指标；**不存敏感正文** |
| `status` | str | `DRAFT / PENDING_REVIEW / APPROVED / REJECTED / ARCHIVED` |
| `confidence` | float | 0..1 |
| `content_hash` | str | 去重与审批绑定 |
| `created_by` | FK User \| null | — |
| `reviewed_by` | FK User \| null | — |
| `reviewed_at` | datetime \| null | — |
| `reject_reason` | str \| null | — |
| `created_at` | datetime | — |

唯一性：`(name, content_hash)` 去重；同内容重复学习只增加证据，不新建候选。

### 2. 技能版本 `SkillVersion`

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | PK | — |
| `skill_name` | str | 技能名 |
| `version` | int | 单调递增 |
| `content` | text | 冻结正文 |
| `content_hash` | str | — |
| `status` | str | `ACTIVE / SUPERSEDED / ROLLED_BACK` |
| `candidate_id` | FK | 来源候选 |
| `approved_by` | FK User | — |
| `approved_at` | datetime | — |
| `parent_version` | int \| null | 回滚链 |

约束：同一 `skill_name` 只有一个 `ACTIVE` 版本。

### 3. 学习流程

```
PostRun 钩子 → 提取候选（DRAFT）
  → 去重/相似合并
  → 安全校验（无密钥/无代码/不扩权/长度）
  → PENDING_REVIEW
  → 人工审核（默认） / 高信任自动批准（可配置）
  → APPROVED → 生成 SkillVersion ACTIVE
```

- **默认只写候选，不激活**。
- 自动批准必须同时满足：`trust >= high`、`risk <= medium`、安全校验通过、非 critical；否则一律人工。
- 学习失败不影响主轮次。

### 4. 运行期冻结

- `RunSpec.skill_snapshot` 记录 `name + version + content_hash`。
- `load_skill` 只加载 `ACTIVE` 版本；不存在则拒绝。
- 恢复运行时按 RunSpec 版本加载，**不使用最新版**；版本被删除/归档则 `RECOVERY_REQUIRED`。
- 技能不能扩大工具面/预算（P2-1 交集规则）。

### 5. 审核 API

- `GET /api/assistant/skill-candidates/?status=pending`
- `GET /api/assistant/skill-candidates/{id}`：正文 + 证据 + diff
- `POST .../{id}/approve`：创建新版本并激活
- `POST .../{id}/reject`：拒绝并记录原因
- `POST .../{id}/archive`：归档
- `POST /api/assistant/skills/{name}/rollback`：回滚到指定版本
- 权限：管理员/技能审核角色；普通用户只能查看与自己相关的候选。

### 6. 安全与质量

- 证据只存 id/指标，不存对话正文；正文单独存候选。
- 禁止候选包含：密钥、URL 外链可执行内容、shell 命令、越权工具声明。
- 长度上限 8 KB；超限拒绝。
- 相似度去重（内容 hash + 名称），避免刷屏。
- 审核操作写审计（谁、何时、哪版、原因）。

## Non-goals

- 不做跨用户技能共享/市场。
- 不做自动发布。
- 不做模型微调。
- 不改变提案/审批语义。

## Capabilities

- ADDED `assistant/skill-governance`：候选、版本、审核、回滚、冻结。
- MODIFIED `assistant/learning`：学习只写候选，不直接激活。
- MODIFIED `assistant/skills`：加载 ACTIVE/冻结版本，拒绝未批准。
- MODIFIED `assistant/run-spec`：技能快照带 version。

## Impact

- `apps/creation/assistant/models.py`：`SkillCandidate`、`SkillVersion`。
- 新迁移（两表 + 唯一/索引）。
- `apps/creation/assistant/learning.py`：候选生成、去重、安全校验。
- `apps/creation/assistant/skills.py`：版本化加载。
- `apps/creation/assistant/runner.py`：PostRun 钩子、RunSpec 版本。
- `apps/creation/assistant/views.py`、`urls.py`、`serializers.py`：审核 API。
- `docs/API.md`：候选/版本/回滚端点。
- 测试：学习治理、去重、提权拒绝、回滚、冻结。

## Acceptance

- [ ] 新学到的技能默认是 `DRAFT/PENDING_REVIEW`，不进入运行。
- [ ] 只有 `APPROVED` 才生成 `ACTIVE` 版本。
- [ ] 同一技能同时只有一个 `ACTIVE` 版本。
- [ ] 回滚后新运行使用回滚版本；旧版本保留。
- [ ] 运行中技能变更不影响已开始的 run；恢复按 RunSpec 版本。
- [ ] 候选不能扩大工具面/预算；含密钥/代码被拒。
- [ ] 学习失败不影响主轮次。

## Risks

| 风险 | 缓解 |
|------|------|
| 审核疲劳 | 去重 + 高信任自动批准（受限） |
| 旧候选过期 | 归档策略 + 证据时间戳 |
| 证据注入 | 只存 id/指标；正文隔离；安全校验 |
| 版本膨胀 | 单技能保留最近 N 版 + 归档 |
| 迁移影响现有技能 | 现有文件技能导入为 v1 ACTIVE |

## Dependencies

- P0-2 RunSpec（技能快照版本）。
- P2-1 SkillPackage（包格式/冻结/权限交集）。
