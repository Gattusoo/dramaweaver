# Design

## Context

见 proposal.md。`AgentConfig.assistant_models` 已有模型字段与消费方（`select_model_for_task` → runner / compaction / session_tree），缺的只是序列化器接线。前两次同构缺口（`max_collab_cost`、韧性三字段）的修复方式均为「序列化器白名单补字段 + 类型校验对齐消费方约束」，本变更沿用同一模式，不引入新机制。

## Goals / Non-Goals

- **Goals**：`assistant_models` 经 API 可写可读回；档位值校验与既有 `assistant_model_id` 的工具调用校验同口径；存量行为零变化
- **Non-Goals**：不改选档逻辑、不动 `summary_model` 兼容、不做前端

## Decisions

### D1: 校验口径：LLM 必需，工具调用仅 medium/large 必需

`assistant_model_id` 走 `validate` 内的 `supports_tools` 检查（`serializers/agent.py:60-63`）。`assistant_models` 三档首先要求 `model_type=LLM`（TTS/IMAGE pk 属配置错误，写入时拒绝）；`medium`/`large` 复用 `supports_tools` 检查，`small` 允许无工具模型——运行期 `compaction._resolve_summary_model` 与 `session_tree` 的分支摘要明确以 `supports_tool_calls=False` 消费 small 档（见 2026-11-25 全量审查修复）。

### D2: 未知档位键 400 而非静默剔除

`{small: 1, mid: 2}` 这类拼错键若静默忽略，配置者会误以为 mid 生效（实际单档回退）。与 `assistant_budget` 白名单「未知字段 400」的既有语义一致。

### D3: null 语义 = 清空该档

`{small: null}` 合法，等同 `small` 未配置（回退 assistant_model）。区别于韧性字段的「拒绝 null」——那些是标量无「清除」语义，这里是字典档位，null 是自然的清除表达，且消费方 `tiers.get(tier_name)` 对 None 的处理就是回退。PATCH 在服务端按档合并：未提交档位保持不变，null 删除该档；显式 `{}` 清空全部档位；PUT 保持整体替换语义（2026-11-25 审查修复）。

### D4: 读侧回显原始 dict，不做合并

`assistant_budget_effective` 有「默认值合并后回显」的先例，但 `assistant_models` 没有默认档位概念（空即回退），原始回显即可——前端「未配置（单档）」的判定看空值，无需 effective 形态。

## Risks / Trade-offs

- **拼错档位名靠 400 拦截**（D2），不做「近似键纠错」——过度设计。
- **is_active/供应商停用后档位失效**：运行时 `select_model_for_task` 已按 `is_active=True, provider__is_active=True` 过滤并回退 None（单档语义），写入时校验「当下有效」即可，不做跨时间点保证——与 `assistant_model_id` 的既有行为一致。

## Open Questions

无——选档逻辑与回退语义均已在归档变更中定案。
