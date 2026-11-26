"""Configurar set de pruebas de habilitación vía RPA (modo automático)."""

import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.rpa_resolucion_service import RPAHabilitacionService
from ewoa.core.views.habilitacion_dian._helpers import _error, _get_empresa

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][set-pruebas-rpa]"


class ConfigurarSetPruebasView(APIView):
    """POST: Configura set de pruebas en el portal DIAN vía RPA."""

    permission_classes = [IsAuthenticated]

    CAMPOS_REQUERIDOS = [
        "link_acceso",
        "nombre_software",
        "pin_software",
    ]

    def post(self, request):
        data = request.data
        empresa = _get_empresa(request)

        if not empresa:
            return _error(
                "El usuario no tiene una empresa asignada. Contacte al administrador."
            )

        # Validar campos requeridos
        faltantes = [c for c in self.CAMPOS_REQUERIDOS if not data.get(c)]
        if faltantes:
            return _error(
                f"Campos requeridos faltantes: {', '.join(faltantes)}",
            )

        logger.info(
            "%s Usuario %s solicita configurar set de pruebas (empresa=%s)",
            LOG_PREFIX,
            request.user,
            empresa.nit,
        )

        result = RPAHabilitacionService().configurar_set_pruebas(
            link_acceso=data["link_acceso"],
            exchange_email=data.get("exchange_email", ""),
            nombre_software=data["nombre_software"],
            pin_software=data["pin_software"],
        )

        if not result:
            return _error("No se recibió respuesta del servicio de automatización.")

        # Extraer resultado de la automatización
        automation = result.get("automation", result)
        if isinstance(automation, dict) and not automation.get("success", False):
            msg = automation.get("message") or result.get(
                "mensaje", "Error en la automatización"
            )
            return _error(msg)

        # Extraer datos del set de pruebas
        datos_set = {}
        if isinstance(automation, dict):
            datos_set = automation.get("data", {})
        elif isinstance(result, dict):
            datos_set = result.get("data", {})

        # Guardar datos en ConfiguracionGeneral para la empresa
        # Claves alineadas con el frontend (PruebasHabilitacionService.ts):
        #   habilitacion_set_pruebas  ← test_set_id
        #   habilitacion_pin          ← software_pin
        #   habilitacion_id_software  ← software_id (UUID del software)
        configs_a_guardar = {
            "habilitacion_set_pruebas": datos_set.get("test_set_id", ""),
            "habilitacion_pin": datos_set.get("software_pin", ""),
            "habilitacion_id_software": datos_set.get("software_id", ""),
        }

        guardados = 0
        for clave, valor in configs_a_guardar.items():
            if valor:
                try:
                    ConfiguracionGeneral.objects.update_or_create(
                        configuracion=clave,
                        defaults={"valor_texto": str(valor)},
                    )
                    guardados += 1
                except Exception as exc:
                    logger.warning(
                        "%s No se pudo guardar config '%s': %s",
                        LOG_PREFIX,
                        clave,
                        exc,
                    )

        logger.info(
            "%s Set de pruebas configurado: %d configs guardadas para empresa %s",
            LOG_PREFIX,
            guardados,
            empresa.nit,
        )

        return Response(
            {
                "success": True,
                "message": "Set de pruebas configurado exitosamente.",
                "datos_set_pruebas": datos_set,
                "configs_guardadas": guardados,
                "rpa_response": result,
            }
        )
