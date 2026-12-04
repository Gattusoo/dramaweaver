# 同类扫描（RC-5）

> 仅在修复缺陷后加载。规则正文见 `CLAUDE.md` R9。

修一个缺陷后回答：“同类的下一个在哪里？”把扫描结果写进 tasks，并至少补一条类级回归；不要只修被报的实例。

## 常用扫描

```bash
# 权限：同类写端点
grep -rn "_own(\|can_write_play\|PermissionDenied" apps/creation/assistant/views.py

# 序列化器白名单
grep -rn "validate_assistant_\|fields = \[" apps/creation/serializers/agent.py

# 开关读取
grep -rn "getattr(settings, \"ENABLE_" apps --include="*.py"

# 同类状态：等待态/终态/重试态
grep -rn "waiting_task\|active_task\|is_terminal\|_TERMINAL" apps

# 同类凭证/配方引用
grep -rn "credential\|provider_id\|model_name" apps/creation --include="*.py"
```

## 扫描维度

- 同类端点：会话写操作、成员操作、凭证/配方引用；
- 同类字段：序列化器白名单、错误码、开关；
- 同类状态：等待态、终态、重试态。

## 结论写法

在 tasks 中记录：扫描范围 → 命中 n 处 → 已修 m 处 → 未修原因/后续 change。
