"""PlayViewSet 的创作者五步流程 action（mixin）。

权限顺序由 DRF 对象权限保证：get_object() → 认证/对象可见性/写权限；
本 mixin 只处理业务校验（episode、step、序列化器、冻结、active_task）。
"""
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from ..permissions import can_write_play
from ..pipeline.creator_flow import (
    FlowError, build_flow, get_script_draft, import_script, resolve_episode,
    run_step, save_script_draft,
)
from ..serializers import (
    FlowRunRequestSerializer, ScriptDraftSaveSerializer, ScriptImportSerializer,
)


def _flow_error(exc: FlowError):
    data = {"detail": str(exc), "reason": exc.reason}
    if exc.blockers:
        data["blockers"] = exc.blockers
    data.update(exc.extra)
    response = Response(data, status=exc.http_status)
    if exc.business_code:
        response.business_code = exc.business_code
    return response


class CreatorFlowMixin:
    """挂在 PlayViewSet 上；依赖 get_object()/request。"""

    def _flow_episode(self, play, source="body"):
        raw = None
        if source == "query":
            raw = self.request.query_params.get("episode")
        else:
            raw = self.request.data.get("episode")
            if raw in (None, ""):
                raw = self.request.query_params.get("episode")
        return resolve_episode(play, raw)

    @action(detail=True, methods=["get"], url_path="flow")
    def flow(self, request, pk=None):
        play = self.get_object()
        try:
            episode = self._flow_episode(play, source="query")
            return Response(build_flow(play, episode))
        except FlowError as exc:
            return _flow_error(exc)

    @action(detail=True, methods=["post"], url_path=r"flow/(?P<step>[^/.]+)/run")
    def flow_run(self, request, step=None, pk=None):
        play = self.get_object()
        if not can_write_play(request.user, play):
            raise PermissionDenied("无权运行该短剧的流程")
        serializer = FlowRunRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data
        try:
            episode = self._flow_episode(play)
            result = run_step(
                play, episode, step,
                force=data.get("force", False),
                confirm_remove=data.get("confirm_remove", False),
            )
        except FlowError as exc:
            return _flow_error(exc)
        status_code = (
            status.HTTP_200_OK if result.get("noop")
            else status.HTTP_202_ACCEPTED
        )
        return Response(result, status=status_code)

    @action(detail=True, methods=["post"], url_path="flow/script/import")
    def flow_script_import(self, request, pk=None):
        play = self.get_object()
        if not can_write_play(request.user, play):
            raise PermissionDenied("无权修改该短剧的剧本")
        serializer = ScriptImportSerializer(data=request.data)
        if not serializer.is_valid():
            errors = serializer.errors
            if "text" in errors:
                return _flow_error(FlowError(
                    "剧本不能为空或超过上限", reason="invalid_script",
                    blockers=[{"code": "invalid_script", "message": "剧本不能为空"}]))
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data
        try:
            episode = self._flow_episode(play)
            result = import_script(
                play, episode, data["text"],
                confirm_remove=data.get("confirm_remove", False))
        except FlowError as exc:
            return _flow_error(exc)
        return Response(result, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get", "put"], url_path="flow/script/draft")
    def flow_script_draft(self, request, pk=None):
        play = self.get_object()
        if request.method == "GET":
            try:
                episode = self._flow_episode(play, source="query")
                return Response(get_script_draft(play, episode))
            except FlowError as exc:
                return _flow_error(exc)
        if not can_write_play(request.user, play):
            raise PermissionDenied("无权修改该短剧的剧本")
        serializer = ScriptDraftSaveSerializer(data=request.data)
        if not serializer.is_valid():
            errors = serializer.errors
            if "expected_version" in errors or "draft" in errors:
                # 缺字段/类型错误是请求不合法（400），不是版本冲突（409）。
                return _flow_error(FlowError(
                    "expected_version 与 draft 必填且格式合法", reason="invalid_draft",
                    http_status=400,
                    blockers=[{
                        "code": "invalid_draft",
                        "message": "expected_version 与 draft 必填且格式合法",
                    }],
                    extra={"errors": errors}))
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data
        try:
            episode = self._flow_episode(play)
            result = save_script_draft(
                play, episode, data["draft"],
                expected_version=data["expected_version"],
                confirm_remove=data.get("confirm_remove", False))
        except FlowError as exc:
            return _flow_error(exc)
        return Response(result)
