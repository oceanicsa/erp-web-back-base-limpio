"""
View: Guardar resolución de facturación ingresada manualmente.

Endpoint: POST /habilitacion-dian/resoluciones/guardar-manual/

Flujo:
    1. El usuario ingresa los datos de la resolución en el frontend.
    2. Django valida con GuardarResolucionManualSerializer.
    3. Se crea el registro en la tabla Resolucion.
    4. Se retorna la resolución creada al frontend.
"""

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.serializers.habilitacion_dian import GuardarResolucionManualSerializer
from ewoa.core.views.habilitacion_dian._helpers import (
    _db_tenant_empresa,
    _error,
    _faclatam_registro_tras_resolucion_habilitacion,
    _get_empresa,
    _tipo_y_bodega_habilitacion_desde_payload,
)
from ewoa.inventory.models.resoluciones import Resolucion, TipoResolucionChoices

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][resolucion-manual]"


class GuardarResolucionManualView(APIView):
    """
    POST: Persiste una resolución de facturación ingresada manualmente.

    Validaciones:
        - Campos requeridos (serializer).
        - numero_final >= numero_inicial.
        - Unicidad por numero_resolucion.
        - El usuario debe tener empresa asignada.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # ── 1. Validar datos ──────────────────────────────────────────
        serializer = GuardarResolucionManualSerializer(data=request.data)
        if not serializer.is_valid():
            logger.warning("%s Datos inválidos: %s", LOG_PREFIX, serializer.errors)
            return _error("Datos inválidos.", errors=serializer.errors)

        data = serializer.validated_data

        # ── 2. Verificar empresa ──────────────────────────────────────
        empresa = _get_empresa(request)
        if not empresa:
            return _error(
                "El usuario no tiene una empresa asignada. Contacte al administrador."
            )

        # ── 3. Verificar unicidad ─────────────────────────────────────
        numero = data["numero_resolucion"]
        if Resolucion.objects.filter(numero_resolucion=numero).exists():
            return _error(
                f"Ya existe una resolución con el número '{numero}'. "
                "Verifique el dato o edítela desde el módulo de resoluciones.",
                http_status=status.HTTP_409_CONFLICT,
            )

        logger.info(
            "%s Usuario %s guarda resolución #%s para %s",
            LOG_PREFIX,
            request.user,
            numero,
            empresa.nit,
        )

        using_db = _db_tenant_empresa(empresa)
        tipo_documento, bodega = _tipo_y_bodega_habilitacion_desde_payload(
            using_db, data
        )
        if not tipo_documento or not bodega:
            return _error(
                "Tipo de documento o bodega no válidos.",
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 4. Crear registro ─────────────────────────────────────────
        try:
            resolucion = Resolucion.objects.using(using_db).create(
                numero_resolucion=numero,
                prefijo_facturacion=data["prefijo"],
                factura_inicial=data["numero_inicial"],
                factura_final=data["numero_final"],
                fecha_expedicion=data["fecha_expedicion"],
                vigencia=data.get("vigencia_meses") or 0,
                clave_tecnica=data.get("clave_tecnica") or "",
                fecha_hasta=data.get("fecha_hasta"),
                tipo=TipoResolucionChoices.HABILITACIÓN,
                tipo_documento=tipo_documento,
                bodega=bodega,
            )
        except Exception as exc:
            logger.exception("%s Error al crear resolución: %s", LOG_PREFIX, exc)
            return _error(
                f"Error al guardar la resolución: {exc}",
                http_status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "%s Resolución #%s (pk=%s) creada",
            LOG_PREFIX,
            resolucion.numero_resolucion,
            resolucion.pk,
        )

        faclatam_registro = _faclatam_registro_tras_resolucion_habilitacion(
            request.user, resolucion, data
        )

        return Response(
            {
                "success": True,
                "message": "Resolución guardada exitosamente.",
                "resoluciones": [_serializar_resolucion(resolucion)],
                "resolucion_id": resolucion.pk,
                "faclatam_registro": faclatam_registro,
            },
            status=status.HTTP_201_CREATED,
        )


# ── Helpers locales ──────────────────────────────────────────────────────


def _serializar_resolucion(r: Resolucion) -> dict:
    """Serializa una resolución al formato esperado por el frontend."""
    return {
        "numero_resolucion": r.numero_resolucion,
        "prefijo": r.prefijo_facturacion,
        "numero_inicial": str(r.factura_inicial),
        "numero_final": str(r.factura_final),
        "fecha_expedicion": str(r.fecha_expedicion) if r.fecha_expedicion else "",
        "vigencia_meses": str(r.vigencia),
        "clave_tecnica": r.clave_tecnica or "",
        "fecha_hasta": str(r.fecha_hasta) if r.fecha_hasta else "",
    }
