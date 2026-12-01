# Tasks

## 1. 实现

- [x] 1.1 保存命名带剧前缀（角色图/镜头图/镜头配音/成片与衍生品 tag）
- [x] 1.2 `_media_path(url, play_pk)` 对带剧前缀 URL 做归属校验（无前缀兼容）
- [x] 1.3 `_download(url, path, play_pk)` 透传 play_pk，剧内产物调用点传入
- [x] 1.4 回归测试：跨剧拒绝 / 同剧放行 / 无前缀兼容 / play_pk=None 不校验

## 2. 验证

- [x] 2.1 全量测试通过（329 项）
- [x] 2.2 `openspec validate --strict` 通过并归档
