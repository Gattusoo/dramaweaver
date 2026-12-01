# Spec Delta

## ADDED Requirements

### Requirement: 生成成本按时长计价

TTS 与 VIDEO 的生成成本估算 SHALL 按实际时长（秒）计价（单价 × Σ 对白时长 或资产时长），SHALL NOT 按镜头/资产**个数**计价。估算结果 SHALL 足以正确触发 `requires_confirm` 安全阈值（¥1.00），不因个数≈时长而系统性低估。

#### Scenario: 多对白镜头 TTS 不低估

- **WHEN** redo_scene 含 5 个 ~10s 对白镜头
- **THEN** TTS 估算 ≈ 单价 × 50s，而非单价 × 5；≥ ¥1.00 时标 requires_confirm
