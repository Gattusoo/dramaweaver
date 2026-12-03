# Design: 供应商模型元数据透传

## D1 字段映射

| 上游显式字段 | `capabilities` | 规则 |
|---|---|---|
| `context_length` / `context_window` | `context_window` | 正整数；0/缺失不写 |
| `architecture.input_modalities` 含 `image` | `supports_vision: true` | 仅显式包含才写 |
| `pricing.prompt === 0 && pricing.completion === 0` | `is_free: true` | 仅两者都明确为 0 才写；缺失不算 |
| 供应商自有 `is_free` 布尔 | `is_free` | 严格 `true` 才写 |

不按模型名、家族名、供应商名推断。

## D2 实时发现

- OpenAI 兼容：遍历 `data[]`，读取 `id`、`context_length`、`architecture`、`pricing`；只保留显式值。
- Claude：读取 `id` / `display_name`；若响应无上下文/价格字段，不写。
- 解析失败或字段类型异常时忽略该字段，不影响模型列表返回。

## D3 静态清单

- 只为官方文档明确给出上下文/免费/视觉能力的模型补充键。
- 未核实的模型保持空 `capabilities`；不得用猜测填满。

## D4 前端契约

- 发现结果 `models[]` 继续使用现有可选 `capabilities` / `cost_config`。
- 前端只读展示；`is_free` 表示供应商侧不收费，不等于平台积分免费。
- 缺省字段前端不展示，不显示「未知」占位。

## D5 测试

- 假端点返回完整元数据 → 断言映射。
- 假端点缺字段 → 断言不写键。
- 部分价格字段为 0、另一项非 0 → 断言不写 `is_free`。
- 静态清单模型导入后 `AIModel.capabilities` 保留键。
