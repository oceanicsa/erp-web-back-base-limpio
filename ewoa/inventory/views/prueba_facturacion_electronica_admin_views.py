"""API interna: prueba de facturación electrónica desde admin."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.views.internal_views import IsAdminServiceToken
from ewoa.inventory.services.prueba_facturacion_electronica_admin_service import (
    PruebaFacturacionElectronicaAdminError,
    PruebaFacturacionElectronicaAdminService,
)


class PruebaFacturacionElectronicaAdminView(APIView):
    """
    POST /api/internal/empresas/<empresa_id>/prueba-facturacion-electronica/

    Ejecuta FEP + NCV de prueba sobre la empresa configurada (solo id=15).
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        try:
            empresa_id = int(empresa_id)
        except (TypeError, ValueError):
            return Response(
                {"error": "empresa_id inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            resultado = PruebaFacturacionElectronicaAdminService.ejecutar(empresa_id)
        except PruebaFacturacionElectronicaAdminError as exc:
            return Response(
                {
                    "exito": False,
                    "etapa": exc.etapa,
                    "mensaje": exc.mensaje,
                    "detalle": exc.detalle,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        http_status = (
            status.HTTP_200_OK
            if resultado.get("exito")
            else status.HTTP_422_UNPROCESSABLE_ENTITY
        )
        return Response(resultado, status=http_status)
