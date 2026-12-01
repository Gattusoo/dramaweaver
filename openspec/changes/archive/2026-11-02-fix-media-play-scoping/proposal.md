# Proposal

## Why

`/code-review max` 指出媒体跨剧引用缺陷：短剧私有生成产物（角色参考图、镜头图、镜头配音、成片母版与衍生品）保存时文件名未带短剧前缀，且 `_media_path` 只做 MEDIA_ROOT 边界检查、不校验剧归属——某一短剧的合成任务可引用另一短剧的媒体文件（如 A 剧合成读 B 剧的镜头图/配音/母版，B 剧 redo 会连带失效 A 剧产物）。需保存命名带剧前缀、读取按剧归属强校验。

## What Changes

- 保存命名带剧前缀：角色参考图 `char_{pk}` → `play{pk}_char_{pk}`、镜头图 `shot_{pk}` → `play{pk}_shot_{pk}`、镜头配音 `shot_{pk}` → `play{pk}_shot_{pk}`、成片/衍生品 tag `ep{n}_v{pk}` → `play{pk}_ep{n}_v{pk}`（HLS 分片目录随 tag 带前缀）
- 读取强校验：`_media_path(url, play_pk=None)` 对带剧前缀 URL 做归属校验（play_pk 给定且不匹配 → ValueError）；`_download(url, path, play_pk=None)` 透传；剧内产物调用点（镜头图/配音/母版）传入 play_pk；无前缀 URL（历史数据、共享素材库 BGM/水印/LUT/片头片尾/音效）不做剧归属校验，向后兼容
- 新增回归测试：跨剧前缀文件被 `_media_path`/`_download` 拒绝、同剧放行、无前缀兼容、play_pk=None 不校验

## Non-goals

- 不改共享素材库（BGM/水印/LUT/INTRO/OUTRO/SFX）的访问控制（is_public / 属主校验已另有实现）
- 不改存储目录按属主分目录（更大重构，留待后续）

## Capabilities

### Modified Capabilities

- `production/video-composition`：新增"媒体文件剧归属校验"需求
