# Tasks

## 1. 实现

- [x] 1.1 `_try_provider` 区分 4xx：不计入熔断（429 退避重试、其他 4xx 直接降级）
- [x] 1.2 回归测试：4xx 不打开熔断 / 429 重试不熔断 / 5xx 对照打开熔断

## 2. 验证

- [x] 2.1 全量测试通过
- [x] 2.2 `openspec validate --strict` 通过并归档
