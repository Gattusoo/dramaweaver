# ai-gateway/cost-tracking Specification

## Purpose
定义 AI 调用的成本计算和记录机制——每次调用根据模型类型和用量计算费用，写入 CostRecord，关联 TaskRecord 和 Asset。

## Requirements

### Requirement: 成本计算

系统 SHALL 根据 provider_type 计算每次调用的费用：LLM = input_tokens * cost_config.input_per_1k/1000 + output_tokens * cost_config.output_per_1k/1000；IMAGE = image_count * cost_config.cost_per_image；TTS = audio_seconds * cost_config.cost_per_second；VIDEO = video_seconds * cost_config.cost_per_second。cost_config 取自 AIModel 的配置。

#### Scenario: LLM 成本计算

- **WHEN** DeepSeek-V3 调用消耗 input_tokens=3500, output_tokens=1200，cost_config={input_per_1k: 0.001, output_per_1k: 0.002}
- **THEN** total_cost = 3500/1000*0.001 + 1200/1000*0.002 = 0.0059 CNY

#### Scenario: TTS 成本计算

- **WHEN** CosyVoice 调用合成 5.2 秒音频，cost_config={cost_per_second: 0.01}
- **THEN** total_cost = 5.2 * 0.01 = 0.052 CNY

### Requirement: CostRecord 写入

系统 SHALL 在每次 AI 调用成功后创建 CostRecord，记录 play FK、task_record FK、provider FK、model、provider_type、usage（JSON）、unit_cost、total_cost、currency。同时更新 TaskRecord.cost 和 Asset.cost 字段。

#### Scenario: 记录图片生成费用

- **WHEN** SD 生成一张图片成功，费用 0.0 CNY（本地部署）
- **THEN** 创建 CostRecord total_cost=0.0，TaskRecord.cost += 0.0，Asset.cost = 0.0

#### Scenario: 记录降级调用的费用

- **WHEN** 主 provider DeepSeek 失败，降级到 OpenAI GPT-4o 成功
- **THEN** CostRecord 记录 provider=OpenAI, model=gpt-4o，费用按 GPT-4o 的 cost_config 计算
