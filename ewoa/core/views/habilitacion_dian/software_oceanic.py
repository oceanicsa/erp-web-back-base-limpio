"""
View: Software ID / PIN desde ConsultarFEL (ruta Oceanic).
"""

import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.consulta_fel_oceanic_service import (
    ConsultaFelOceanicError,
    consultar_software_facturacion_por_nit,
)
from ewoa.core.views.habilitacion_dian._helpers import _error, _get_empresa, _normalizar_nit

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][software-oceanic]"


class SoftwareOceanicView(APIView):
    """
    GET /habilitacion-dian/software-oceanic/

    Usa el NIT de la empresa del usuario (o query ?nit=) y consulta
    ConsultarFEL 2..5 hasta encontrar identifier y pin.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa = _get_empresa(request)
        if not empresa:
            return _error("El usuario no tiene empresa asociada")

        nit_param = (request.query_params.get("nit") or "").strip()
        nit = _normalizar_nit(nit_param) if nit_param else _normalizar_nit(empresa.nit)
        if not nit:
            return _error("No se pudo determinar el NIT de la empresa")

        if nit_param and nit != _normalizar_nit(empresa.nit):
            return _error(
                "El NIT solicitado no coincide con la empresa de la sesión",
                http_status=403,
            )

        try:
            data = consultar_software_facturacion_por_nit(nit)
        except ConsultaFelOceanicError as exc:
            logger.warning("%s NIT %s: %s", LOG_PREFIX, nit, exc)
            return _error(
                str(exc),
                extra={"detalle": exc.detalle} if exc.detalle else None,
            )

        logger.info(
            "%s Software obtenido para NIT %s desde %s",
            LOG_PREFIX,
            nit,
            data.get("consultarfel_base"),
        )
        return Response(
            {
                "success": True,
                "message": "Software Oceanic encontrado",
                "data": {
                    "nit": data["nit"],
                    "software_id": data["software_id"],
                    "pin": data["pin"],
                    "origen": data.get("consultarfel_base"),
                },
            }
        )
