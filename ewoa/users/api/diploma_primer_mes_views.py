from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.users.services import diploma_primer_mes_service as diploma_service


def _respuesta_schema_pendiente(*, mutacion: bool = False):
    payload = {
        "message": "Diploma primer mes pendiente de migrate del tenant",
        "data": {"diploma_primer_mes": None},
        "schema_pending": True,
    }
    if mutacion:
        return Response(payload, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(payload, status=status.HTTP_200_OK)


class DiplomaPrimerMesViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["GET"], url_path="me")
    def me(self, request):
        try:
            data = diploma_service.get_estado_diploma_primer_mes(request.user)
        except diploma_service.DiplomaSchemaNotReady:
            return _respuesta_schema_pendiente()
        return Response(
            {"message": "Diploma primer mes obtenido", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["GET"], url_path="descargar-pdf")
    def descargar_pdf(self, request):
        try:
            pdf_bytes, filename = diploma_service.generar_pdf_diploma(request.user)
        except diploma_service.DiplomaSchemaNotReady:
            return _respuesta_schema_pendiente()
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)

        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    @action(detail=False, methods=["POST"], url_path="marcar-notificacion-vista")
    def marcar_notificacion_vista(self, request):
        diploma_id = request.data.get("diploma_id")
        if diploma_id is None:
            return Response(
                {"error": "diploma_id es obligatorio"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            diploma_pk = int(diploma_id)
        except (TypeError, ValueError):
            return Response(
                {"error": "diploma_id inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            diploma_service.marcar_notificacion_vista(request.user, diploma_pk)
            data = diploma_service.get_estado_diploma_primer_mes(request.user)
        except diploma_service.DiplomaSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {"message": "Notificación de diploma marcada como vista", "data": data},
            status=status.HTTP_200_OK,
        )
