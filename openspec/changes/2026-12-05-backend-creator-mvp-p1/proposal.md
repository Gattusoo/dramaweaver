# Proposal: 创作者 MVP P1 增强（参考图 / 风格预设 / BGM 授权 / 多集）

> ❄️ **冻结为调优 backlog（2026-12-07）**：六项能力多项「按真实样本调优」，而当前没有真实样本；待 `2026-12-07-backend-shortplay-agent-mvp` 首集真实成片出来后，按证据排优先级并另立实施 change。见 D-032。

> 状态：规划中（0 任务）。2026-12-05 从 `2026-12-01-creator-mvp-flow` 的 §8 拆出：
> 该 change 的 P0 五步 MVP 已交付并进入归档；以下六项明确不阻塞 MVP，按 R2 单 change 单主题另立。

## Why

`2026-12-01-creator-mvp-flow` 已交付单集 1–3 分钟竖屏动态分镜的完整五步路径（script → cast → storyboard → assets → compose）。以下能力在 MVP 验收中被有意排除，但对成片质量与多集扩展有明确价值，需要独立规划、独立验收：

1. 图像适配器参考图能力不一致，角色一致性只能靠提示词；
2. 缺少统一风格预设，逐项目手调色调/字幕/转场成本高；
3. BGM 素材库没有授权元数据，无法安全进入默认库；
4. 同镜多角色时参考图选择会冲突；
5. 分镜 15–25 镜 / 3–6 秒约束需要按真实样本调优；
6. 多集向导需要跨集角色一致性与失败隔离，超出 MVP 单集范围。

## What Changes

- **参考图能力**：图像适配器（SD/ComfyUI 或供应商原生）补 `supports_reference` 与能力探测；`cast`/`assets` 按能力决定是否派发参考图，不再假定所有适配器一致。
- **风格预设**：提供一套 `animatic_v1` 风格（色调/字幕/转场/Ken Burns 变体）并从配方到任务端到端接线。
- **BGM 授权元数据**：`license/source/attribution` 字段与素材库校验；无授权素材不进入默认库。
- **多角色同镜参考图**：同镜多个角色时的参考图选择与冲突提示。
- **分镜质量调优**：按真实样本调整 15–25 镜/3–6 秒约束与提示词模板。
- **多集向导**：跨集角色一致性、批量步骤状态与失败隔离；实施时按本项要求另立独立 change 并迁移本条。

## Non-goals

- 不修改 P0 五步流程契约、`auto_advance`/`tts_enabled` 语义与既有端点形状。
- 不新增生产引擎；复用既有生成任务与资产模型。
- 不引入未授权 BGM 或自动生成 BGM。
- 不把多集向导塞回单集 MVP change。

## Impact

- `apps/ai_gateway/adapters/`：参考图能力探测与参数。
- `apps/creation/tasks.py` / `pipeline/creator_flow.py` / `pipeline/dispatcher.py`：风格预设、参考图选择、BGM 授权校验接线。
- `apps/creation/models/` 或素材库模型：BGM 授权字段与迁移（实施时按 R1 补 spec delta）。
- `docs/API.md`：新增/变更字段与能力标记。
- 前端：`shortplayweb` 按后端契约另立 change；本仓不写前端代码。

## Acceptance

- 每项实施前补齐 proposal/design/spec delta，并按 R3 跑门禁与全量测试。
- 参考图、BGM 授权、多角色同镜均有正向/负向用例；能力缺失时降级告警，不阻塞主流程。
- 多集向导以独立 change 交付，不改变单集 MVP 行为。
