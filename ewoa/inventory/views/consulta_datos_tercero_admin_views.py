"""
API interna: consulta DIAN para datos de facturación (admin).
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.views.internal_views import IsAdminServiceToken
from ewoa.inventory.services.consulta_datos_tercero_admin_service import (
    ConsultaDatosTerceroAdminError,
    consultar_datos_tercero_sync_admin,
)


class ConsultarDatosTerceroDianAdminView(APIView):
    """
    POST /api/internal/empresas/<empresa_id>/consultar-datos-tercero-dian/
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        numero = (request.data or {}).get("numero") or ""
        tipo_uuid = (request.data or {}).get("tipo_identificacion_uuid") or ""
        if not numero or not tipo_uuid:
            return Response(
                {"error": "numero y tipo_identificacion_uuid son obligatorios."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            resultado = consultar_datos_tercero_sync_admin(
                int(empresa_id), str(numero), str(tipo_uuid)
            )
        except ConsultaDatosTerceroAdminError as exc:
            return Response(
                {
                    "ok": False,
                    "etapa": exc.etapa,
                    "message": exc.mensaje,
                    "data": None,
                },
                status=status.HTTP_200_OK,
            )
        return Response({"ok": True, "data": resultado}, status=status.HTTP_200_OK)
