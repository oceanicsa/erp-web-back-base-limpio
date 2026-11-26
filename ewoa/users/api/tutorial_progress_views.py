from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.users.api.serializers import (
    TutorialLegacyMigrationSerializer,
    TutorialModuleUpdateSerializer,
)
from ewoa.users.services import tutorial_progress_service as tutorial_service


def _respuesta_schema_pendiente(*, mutacion: bool = False):
    """GET: 200 con progreso vacío y sin prompt. Mutaciones: 503 claro."""
    payload = {
        "message": "Progreso tutorial pendiente de migrate del tenant",
        "data": tutorial_service.empty_progress_payload(),
        "schema_pending": True,
    }
    if mutacion:
        return Response(payload, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(payload, status=status.HTTP_200_OK)


class TutorialProgresoViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["GET", "PATCH"], url_path="me")
    def me(self, request):
        if request.method == "GET":
            try:
                progress = tutorial_service.get_or_create_progress(request.user)
            except tutorial_service.TutorialSchemaNotReady:
                return _respuesta_schema_pendiente()
            return Response(
                {
                    "message": "Progreso tutorial obtenido correctamente",
                    "data": tutorial_service.serialize_progress(progress),
                },
                status=status.HTTP_200_OK,
            )

        serializer = TutorialModuleUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        try:
            progress = tutorial_service.update_module_progress(
                request.user,
                module=validated["module"],
                step_id=validated.get("step_id"),
                completed=validated.get("completed"),
                product_id=validated.get("product_id"),
            )
        except tutorial_service.TutorialSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)

        return Response(
            {
                "message": "Progreso tutorial actualizado correctamente",
                "data": tutorial_service.serialize_progress(progress),
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["POST"], url_path="registrar-vista-bienvenida")
    def registrar_vista_bienvenida(self, request):
        try:
            progress = tutorial_service.record_onboarding_prompt_view(request.user)
        except tutorial_service.TutorialSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        return Response(
            {
                "message": "Vista de bienvenida registrada",
                "data": tutorial_service.serialize_progress(progress),
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["POST"], url_path="descartar-prompt-bienvenida")
    def descartar_prompt_bienvenida(self, request):
        try:
            progress = tutorial_service.dismiss_onboarding_auto_prompt(request.user)
        except tutorial_service.TutorialSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        return Response(
            {
                "message": "Prompt de bienvenida descartado",
                "data": tutorial_service.serialize_progress(progress),
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["POST"], url_path="migrar")
    def migrar(self, request):
        serializer = TutorialLegacyMigrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            progress = tutorial_service.migrate_legacy_progress(
                request.user,
                serializer.validated_data,
            )
        except tutorial_service.TutorialSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        return Response(
            {
                "message": "Progreso tutorial migrado correctamente",
                "data": tutorial_service.serialize_progress(progress),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["DELETE"],
        url_path=r"modulo/(?P<module_key>[^/.]+)",
    )
    def reset_modulo(self, request, module_key=None):
        if module_key not in tutorial_service.ALL_MODULE_KEYS:
            return Response(
                {"error": "Módulo de tutorial inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            progress = tutorial_service.reset_module_progress(request.user, module_key)
        except tutorial_service.TutorialSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        return Response(
            {
                "message": f"Tutorial {module_key} reiniciado correctamente",
                "data": tutorial_service.serialize_progress(progress),
            },
            status=status.HTTP_200_OK,
        )
