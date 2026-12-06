# Harness 指标与月度复盘

> 目的：把“最近开发是否变好”从感觉变成可比较的数据。
> 数据文件：`docs/engineering/harness-metrics.jsonl`（append-only，一行一条，不手工编辑历史）。
> 记录脚本：`python scripts/harness_metrics.py ...`。

## 1. 记录什么

| 字段 | 来源 | 用途 |
|---|---|---|
| `quality_gate.errors/warnings/infos` | `scripts/quality_gate.py --json` | 门禁错误是否清零；warning 是否逐条确认 |
| `tests.exit_code/tests/duration_seconds` | `python manage.py test apps`（`--run-tests`） | 全量测试是否通过、用例数、耗时趋势 |
| `fresh_eyes_blocking` | 人工填 | 独立审查发现的 blocking 数 |
| `flaky` | 人工填 | 本轮遇到的 flaky 用例数（R8：flaky 即缺陷） |
| `rework` | 人工填 | 本轮是否返工；用于计算返工占比 |
| `git_head/branch/change` | git + 参数 | 可追溯到具体提交/change |

## 2. 用法

```bash
# 每次 gate/归档后记录一次（快，不跑全量测试）
python scripts/harness_metrics.py record --change <change-name>

# 归档前记录全量测试（慢，建议只在里程碑/归档时跑）
python scripts/harness_metrics.py record --change <change-name> --run-tests

# 记录一次 fresh-eyes + 返工标记
python scripts/harness_metrics.py record --change <change-name> \
  --fresh-eyes-blocking 2 --flaky 1 --rework --note "P1 审查返工"

# 查看最近记录
python scripts/harness_metrics.py report --last 10
```

## 3. 月度复盘问题

1. `quality_gate.error` 是否长期为 0？出现 error 的原因是哪一类（SPEC/FLAG/PERM/TASK/GIT/RUNTIME）？
2. `warning` 是否只是“留着不管”？本月新增了几条、清掉了几条？
3. 全量测试耗时是否明显上升？用例数增加是否与覆盖提升匹配？
4. `fresh_eyes_blocking` 是否下降？如果持续上升，是 spec 变复杂还是审查矩阵缺项？
5. `rework=true` 的 change 占比是否低于 2026-11 的 39.6%？复发的根因是哪一种？
6. 需要更新哪些规则/skill/reference？只把在 ≥2 个 change 出现的模式上升为规则。

## 4. 约束

- 指标是**观察**，不是门禁；不要为了指标好看跳过真实测试或隐瞒 warning。
- 不要把 token、密钥、用户隐私写进 `note`；指标文件会进版本库。
- 指标文件保持 append-only；需要修正历史时新增一条说明记录，不删旧行。
