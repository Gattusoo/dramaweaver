"""创作者 flow 请求序列化器（响应由 pipeline.creator_flow 组装）。"""
from rest_framework import serializers


class FlowRunRequestSerializer(serializers.Serializer):
    episode = serializers.IntegerField(required=False, allow_null=True)
    force = serializers.BooleanField(required=False, default=False)
    confirm_remove = serializers.BooleanField(required=False, default=False)


class ScriptImportSerializer(serializers.Serializer):
    episode = serializers.IntegerField(required=False, allow_null=True)
    text = serializers.CharField(allow_blank=False, trim_whitespace=False)
    confirm_remove = serializers.BooleanField(required=False, default=False)


class ScriptDraftSaveSerializer(serializers.Serializer):
    episode = serializers.IntegerField(required=False, allow_null=True)
    expected_version = serializers.IntegerField(min_value=1)
    confirm_remove = serializers.BooleanField(required=False, default=False)
    draft = serializers.JSONField()
