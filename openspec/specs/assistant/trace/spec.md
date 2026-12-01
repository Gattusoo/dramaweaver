# assistant/trace Specification

## Purpose
定义助手轮次级 trace 与 span：把一次轮次拆成模型调用/工具调用的 span 树，记录 token/费用归因，落库到 TaskRecord 并推送关键 span 到事件流。

## Requirements

### Requirement: 轮次 trace 与 span 树

每次助手轮次 SHALL 生成一个 trace（trace_id + 起止时间 + outcome + totals + spans）。spans 为扁平列表，每个 span SHALL 含 span_id、parent_id、kind、name、started_at、duration_ms、status、attributes。kind SHALL 至少支持 turn、model_call、tool_call。

#### Scenario: 一次含工具调用的轮次

- **WHEN** 一轮中模型调用 2 次、工具调用 3 次
- **THEN** trace.spans 含 1 个 turn span、2 个 model_call span、3 个 tool_call span，均以 turn span 为父

### Requirement: 模型调用的 token 与费用归因

每个 model_call span SHALL 记录 provider、model、input_tokens、output_tokens、cost，以及 triggered_by_tool（该次模型调用前最后一个工具名）。trace.totals SHALL 聚合整轮 model_calls、input_tokens、output_tokens、cost。

#### Scenario: 工具结果导致 token 膨胀

- **WHEN** get_scene 返回大结果后紧接着的模型调用 input_tokens 显著升高
- **THEN** 该 model_call span 的 triggered_by_tool 为 get_scene，可据 input_tokens 定位膨胀来源

#### Scenario: 费用归因

- **WHEN** 一轮结束
- **THEN** trace.totals.cost 等于各 model_call span cost 之和，与该轮 CostRecord 一致

### Requirement: 工具调用的韧性画像

每个 tool_call span SHALL 记录 tool、args_summary、is_error、attempts、retries、repaired、error_class，反映该调用的重试与修复过程。

#### Scenario: 经重试成功的工具

- **WHEN** 某 TRANSIENT 工具调用重试 1 次后成功
- **THEN** 该 tool_call span 的 attempts 为 2、retries 为 1、status 为 ok

### Requirement: trace 落库与推送

轮次结束时系统 SHALL 将完整 trace 写入对应 ASSISTANT_TURN TaskRecord 的 output_summary.trace（复用 JSONField，无迁移）。关键 span（model_call / tool_call）SHALL 在结束时推送到会话事件流（span 事件），推送失败 SHALL 只记日志不阻断 agent 循环。

#### Scenario: 轮次结束查看 trace

- **WHEN** 一轮 done
- **THEN** 该轮 TaskRecord.output_summary.trace 含完整 span 树与 totals

#### Scenario: 事件流推送失败

- **WHEN** Redis 不可用导致 span 推送失败
- **THEN** 仅记日志，trace 仍完整落库，agent 循环不受影响
