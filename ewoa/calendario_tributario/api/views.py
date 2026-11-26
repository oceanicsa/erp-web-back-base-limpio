"""
API tenant: consulta de calendario tributario (solo lectura).
"""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.calendario_tributario.models import CtuCalendarioAnio
from ewoa.calendario_tributario.services.calendario_json_io import (
    export_calendario_json,
    obtener_calendario_publicado,
)


class CalendarioTributarioConsultaViewSet(viewsets.GenericViewSet):
    """Calendarios en BD empresa (publicado=True).

    Origen: propagación admin (catalog sync) o comando
    ``calendario_tributario_sync_desde_admin <anio> <empresa_id>``.
    """

    permission_classes = [IsAuthenticated]
    queryset = CtuCalendarioAnio.objects.filter(publicado=True).order_by("-anio")

    def list(self, request):
        rows = list(self.get_queryset().values("anio", "actualizado_en", "fuente"))
        return Response(
            {
                "message": "Años de calendario tributario disponibles",
                "data": rows,
            }
        )

    @action(
        detail=False,
        methods=["get"],
        url_path=r"consulta/(?P<anio>[0-9]{4})",
    )
    def consulta(self, request, anio=None):
        try:
            anio_int = int(anio)
        except (TypeError, ValueError):
            return Response(
                {"message": "Año inválido.", "data": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        calendario = obtener_calendario_publicado(anio_int)
        if calendario is None:
            return Response(
                {
                    "message": (
                        "No hay calendario publicado para ese año. "
                        "Contacte a soporte si acaba de publicarse en administración."
                    ),
                    "data": None,
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {
                "message": "Calendario tributario",
                "data": export_calendario_json(calendario),
            }
        )
