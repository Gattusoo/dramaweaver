# 结构性迁移检查（RC-9 / RC-10）

> 仅当变更涉及目录重排、包改名、应用拆分/合并、模块移动时加载。规则正文见 `CLAUDE.md` R7。

## 清单

- [ ] 迁移前记录测试收集数；迁移后再次收集，差异必须逐条解释；
- [ ] 每个含 `.py` 的包目录有 `__init__.py`（缺失会导致 `unittest discover` 静默漏测）；
- [ ] `grep` 旧模块路径清零（Celery 任务名、`db_table`、项目名等有意保留项除外）；
- [ ] 入口文档（`docs/API.md` 等）表头、示例、路径同步更新；
- [ ] 一次性迁移脚本/备份/日志在迁移完成后删除或归档，不入版本库；
- [ ] 至少一条“从新路径导入并执行”的 smoke 测试，证明不是只改了 import 文本。

## 反例（2026-11-02）

`shortplay` → `dvadmin/` + `apps/` 迁移：缺 `dvadmin/system/__init__.py`，`unittest discover` 静默漏掉 9 个 system 测试；`_migrate/` 一次性脚本反而被 initial commit 收入版本库。
