# distribution/cost-analytics Specification

## Purpose
定义费用分析与数据看板 API——按 Play 聚合总费用、按 provider/model 分组统计、生产统计、发布状态汇总。

## Requirements

### Requirement: 按 Play 聚合费用

系统 SHALL 提供 GET /api/analytics/plays/{id}/cost/ 端点，返回该 Play 下所有 CostRecord 的 total_cost 总和，以及按 provider_type（LLM/TTS/IMAGE/VIDEO）分组的费用明细。

#### Scenario: 查询 Play 总费用

- **WHEN** admin 或 Play 的 producer 请求 GET /api/analytics/plays/{id}/cost/
- **THEN** 返回 {total: 125.50, by_type: {LLM: 30.00, IMAGE: 50.00, TTS: 20.00, VIDEO: 25.50}}

### Requirement: 按供应商和模型分组

系统 SHALL 提供 GET /api/analytics/cost/by-provider/ 和 GET /api/analytics/cost/by-model/ 端点，支持按时间范围过滤，返回各供应商/模型的调用次数、总费用、平均费用。

#### Scenario: 按供应商分组

- **WHEN** admin 请求 GET /api/analytics/cost/by-provider/?start_date=2026-10-01
- **THEN** 返回 [{provider: "DeepSeek", call_count: 500, total_cost: 15.00, avg_cost: 0.03}, ...]

### Requirement: 生产统计

系统 SHALL 提供 GET /api/analytics/production/stats/ 端点，返回生产统计：Play 总数、已完成数、进行中数、平均生成时长、平均每 Play 费用。

#### Scenario: 查看生产统计

- **WHEN** admin 请求 GET /api/analytics/production/stats/
- **THEN** 返回 {total_plays: 50, completed: 30, in_progress: 15, avg_duration_hours: 2.5, avg_cost_per_play: 125.50}

### Requirement: 发布状态汇总

系统 SHALL 提供 GET /api/analytics/publications/summary/ 端点，返回发布状态汇总：已发布数、审核中数、被拒数、按渠道分组的发布数。

#### Scenario: 查看发布汇总

- **WHEN** admin 请求 GET /api/analytics/publications/summary/
- **THEN** 返回 {total: 300, published: 250, reviewing: 20, rejected: 30, by_channel: {douyin: 150, kuaishou: 100, ...}}
