# Spec Delta

## ADDED Requirements

### Requirement: 字幕内容时效性

系统 SHALL 确保视频合成烧录的字幕内容与当前分镜对白一致。当分镜重做导致某 Shot 的对白变化时，系统 SHALL 作废该集自动字幕轨（AUTO），使其在合成前重新生成；手动/翻译字幕不受影响。

#### Scenario: 对白变化作废自动字幕

- **WHEN** 某 Shot 的分镜重做使 dialogue 改变
- **THEN** 该集 zh-CN AUTO 字幕轨 status 变为 SUPERSEDED，且合成派发前重新生成
