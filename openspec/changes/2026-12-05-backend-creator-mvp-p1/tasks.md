# Tasks: 创作者 MVP P1 增强

> 来源：2026-12-05 从 `2026-12-01-creator-mvp-flow` §8 拆出（原文 8.1–8.6）。
> P0 五步 MVP 已交付；本 change 六项均不阻塞 MVP。
> 实施前按 R1 补 design/spec delta，并在对应任务中写明 Scenario 与测试证据。

## 1. 参考图与风格

- [ ] 1.1 图像适配器参考图能力：SD/ComfyUI 或供应商原生参考图；`supports_reference` 与能力探测
- [ ] 1.2 风格预设：一套 `animatic_v1` 风格（色调/字幕/转场/Ken Burns 变体）端到端接线
- [ ] 1.3 多角色同镜参考图：同镜多个角色时的参考图选择与冲突提示

## 2. BGM 与分镜质量

- [ ] 2.1 BGM 授权元数据：license/source/attribution 字段与素材库校验；无授权不进入默认库
- [ ] 2.2 分镜质量调优：按真实样本调整 15–25 镜/3–6 秒约束与提示词模板

## 3. 多集

- [ ] 3.1 多集向导：跨集角色一致性、批量步骤状态与失败隔离（实施时按本条要求另立独立 change 并迁移）

## Boundaries

- 不改 `2026-12-01-creator-mvp-flow` 已归档的 P0 五步契约与端点形状。
- 真实供应商参考图/BGM 验证登记 `docs/harness/verification-ledger.md`，不得以 fake 验证声称已验证。
