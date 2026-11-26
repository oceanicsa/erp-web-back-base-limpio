"""
View: Crear nueva resolución de facturación vía RPA (modo automático).

Endpoint: POST /habilitacion-dian/resoluciones/crear/

Flujo:
    1. Frontend envía credenciales DIAN + datos de la resolución a crear.
    2. Django valida con CrearResolucionSerializer.
    3. Se invoca al microservicio RPA (Node.js) que:
       a) Hace login en el portal MUISCA de la DIAN.
       b) Navega a Solicitar Numeración de Facturación.
       c) Llena el formulario (prefijo, tipo factura, rango, establecimiento).
       d) Crea borrador → definitivo → doble firma OTP.
       e) Descarga el PDF de la resolución creada.
       f) Extrae datos del PDF.
    4. Django guarda la resolución en BD (update_or_create).
    5. Se retorna la resolución al frontend.
"""

import logging
from datetime import date as date_type

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.serializers.habilitacion_dian import CrearResolucionSerializer
from ewoa.core.services.rpa_resolucion_service import RPAHabilitacionService
from ewoa.core.views.habilitacion_dian._helpers import (
    _db_tenant_empresa,
    _error,
    _faclatam_registro_tras_resolucion_habilitacion,
    _get_empresa,
    _tipo_y_bodega_habilitacion_desde_payload,
)
from ewoa.inventory.models.resoluciones import Resolucion, TipoResolucionChoices

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][crear-resolucion]"


class CrearResolucionView(APIView):
    """
    POST: Login en DIAN → crear resolución → doble firma OTP → descarga PDF → guarda en BD.

    El RPA retorna (vía responseBuilder.success):
        automation.data.datos_resolucion = {
            numero_formulario, modalidad, prefijo,
            desde_numero, hasta_numero, tipo_solicitud,
            vigencia, fecha_expedicion, fecha_hasta
        }
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # ── 1. Validar entrada ────────────────────────────────────────
        serializer = CrearResolucionSerializer(data=request.data)
        if not serializer.is_valid():
            return _error("Datos inválidos.", errors=serializer.errors)

        data = serializer.validated_data
        empresa = _get_empresa(request)
        if not empresa:
            return _error(
                "El usuario no tiene una empresa asignada. Contacte al administrador."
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

        nit_empresa = data.get("nit_empresa") or ""
        modo_login = data.get("modo_login", "tercero")
        prefijo = data["prefijo"]

        logger.info(
            "%s Usuario %s solicita crear resolución (modo=%s, NIT=%s, prefijo=%s)",
            LOG_PREFIX,
            request.user,
            modo_login,
            nit_empresa or "(propio)",
            prefijo,
        )

        # ── 2. Invocar RPA ────────────────────────────────────────────
        result = RPAHabilitacionService().crear_resolucion(
            nit_empresa=nit_empresa,
            cedula_representante=data["nit_representante"],
            password=data["password"],
            prefijo=prefijo,
            tipo_facturacion=data["tipo_facturacion"],
            rango_desde=data["rango_desde"],
            rango_hasta=data["rango_hasta"],
            tipo_identificacion=data.get("tipo_identificacion", "13"),
            modo_login=modo_login,
        )

        # ── 3. Error de transporte (red, timeout) ─────────────────────
        if result.get("success") is False and "automation" not in result:
            rpa_http = result.get("http_status")
            if rpa_http == 422:
                gateway_status = status.HTTP_422_UNPROCESSABLE_ENTITY
            elif rpa_http == 401:
                gateway_status = status.HTTP_401_UNAUTHORIZED
            else:
                gateway_status = status.HTTP_502_BAD_GATEWAY
            return _error(
                result.get("message", "Error al crear resolución"),
                http_status=gateway_status,
            )

        # ── 4. Procesar resultado del RPA ─────────────────────────────
        automation = result.get("automation", {})
        rpa_success = automation.get("success", result.get("success", False))
        rpa_message = automation.get("message", result.get("mensaje", "Sin mensaje"))

        if not rpa_success:
            logger.warning(
                "%s RPA error NIT %s: %s",
                LOG_PREFIX,
                nit_empresa or "(propio)",
                rpa_message,
            )
            return _error(rpa_message, http_status=status.HTTP_502_BAD_GATEWAY)

        logger.info(
            "%s RPA exitoso para NIT %s (%.2fs)",
            LOG_PREFIX,
            nit_empresa or "(propio)",
            float(result.get("duracion_segundos", 0)),
        )

        # ── 5. Extraer datos de la resolución ─────────────────────────
        rpa_data = automation.get("data", {})
        # crearResolucion.js usa responseBuilder.success() → data.datos_resolucion
        datos_resolucion = rpa_data.get("datos_resolucion", {})
        # El número de documento viene en num_documento (texto del link PDF)
        num_resolucion = str(
            datos_resolucion.get("numero_formulario")
            or rpa_data.get("num_documento", "")
        ).strip()

        # ── 6. Guardar en BD ──────────────────────────────────────────
        resolucion_guardada = None
        if num_resolucion and datos_resolucion:
            resolucion_guardada = _guardar_resolucion_creada(
                num_resolucion,
                datos_resolucion,
                empresa,
                using_db=using_db,
                tipo_documento=tipo_documento,
                bodega=bodega,
            )

        # ── 7. Construir respuesta ────────────────────────────────────
        resoluciones_response = []
        if resolucion_guardada:
            resoluciones_response.append(
                _serializar_resolucion_bd(resolucion_guardada, datos_resolucion)
            )
        elif datos_resolucion:
            # RPA devolvió datos pero no se pudo guardar — devolver raw
            resoluciones_response.append(
                _serializar_resolucion_raw(datos_resolucion, num_resolucion)
            )

        faclatam_registro = None
        if resolucion_guardada:
            faclatam_registro = _faclatam_registro_tras_resolucion_habilitacion(
                request.user,
                resolucion_guardada,
                data,
                tipo_facturacion=data.get("tipo_facturacion"),
            )

        return Response(
            {
                "success": True,
                "message": rpa_message,
                "resoluciones": resoluciones_response,
                "guardado_en_bd": resolucion_guardada is not None,
                "faclatam_registro": faclatam_registro,
            }
        )


# ═════════════════════════════════════════════════════════════════════════
# Funciones auxiliares (privadas del módulo)
# ═════════════════════════════════════════════════════════════════════════


def _guardar_resolucion_creada(
    num_resolucion: str,
    datos: dict,
    empresa,
    *,
    using_db: str = "default",
    tipo_documento=None,
    bodega=None,
) -> Resolucion | None:
    """
    Crea o actualiza una Resolución a partir de los datos extraídos
    por el RPA del PDF de la DIAN tras crear la resolución.

    Los campos del PDF parser usan snake_case::

        numero_formulario, modalidad, prefijo,
        desde_numero, hasta_numero, tipo_solicitud,
        vigencia, fecha_expedicion (YYYY-MM-DD), fecha_hasta (YYYY-MM-DD)
    """
    try:
        numero = str(datos.get("numero_formulario") or num_resolucion).strip()
        if not numero:
            logger.warning("%s No se pudo determinar número de resolución", LOG_PREFIX)
            return None

        prefijo = (datos.get("prefijo") or "").strip()[:5]
        desde = int(datos.get("desde_numero") or 0)
        hasta = int(datos.get("hasta_numero") or 0)
        vigencia = int(datos.get("vigencia") or 0)

        fecha_exp = _parsear_fecha(datos.get("fecha_expedicion")) or date_type.today()
        fecha_hasta = _parsear_fecha(datos.get("fecha_hasta"))

        # Siempre AUTORIZACIÓN porque se está creando una nueva resolución
        tipo = TipoResolucionChoices.AUTORIZACIÓN

        resolucion, created = Resolucion.objects.using(using_db).update_or_create(
            numero_resolucion=numero,
            defaults={
                "prefijo_facturacion": prefijo,
                "factura_inicial": desde,
                "factura_final": hasta,
                "fecha_expedicion": fecha_exp,
                "vigencia": vigencia,
                "clave_tecnica": "",
                "fecha_hasta": fecha_hasta,
                "tipo": tipo,
                "tipo_documento": tipo_documento,
                "bodega": bodega,
            },
        )

        logger.info(
            "%s Resolución #%s (pk=%s) %s",
            LOG_PREFIX,
            resolucion.numero_resolucion,
            resolucion.pk,
            "creada" if created else "actualizada",
        )
        return resolucion

    except Exception as exc:
        logger.exception("%s Error al guardar resolución creada: %s", LOG_PREFIX, exc)
        return None


def _parsear_fecha(valor: str | None) -> date_type | None:
    """Parsea una fecha 'YYYY-MM-DD'. Retorna None si es inválida."""
    if not valor:
        return None
    try:
        parts = valor.split("-")
        return date_type(int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, IndexError):
        logger.warning("%s Fecha inválida: %s", LOG_PREFIX, valor)
        return None


def _serializar_resolucion_bd(r: Resolucion, rpa_datos: dict | None = None) -> dict:
    """Serializa una resolución de BD al formato del frontend."""
    tipo_solicitud_map = {
        TipoResolucionChoices.AUTORIZACIÓN: "AUTORIZACIÓN",
        TipoResolucionChoices.HABILITACIÓN: "HABILITACIÓN",
    }
    modalidad = ""
    if rpa_datos:
        modalidad = rpa_datos.get("modalidad") or ""
    return {
        "numero_resolucion": r.numero_resolucion,
        "prefijo": r.prefijo_facturacion,
        "numero_inicial": str(r.factura_inicial),
        "numero_final": str(r.factura_final),
        "fecha_expedicion": str(r.fecha_expedicion) if r.fecha_expedicion else "",
        "vigencia_meses": str(r.vigencia),
        "clave_tecnica": r.clave_tecnica or "",
        "fecha_hasta": str(r.fecha_hasta) if r.fecha_hasta else "",
        "modalidad": modalidad,
        "tipo_solicitud": tipo_solicitud_map.get(r.tipo, ""),
    }


def _serializar_resolucion_raw(datos: dict, num_resolucion: str) -> dict:
    """Serializa datos crudos del RPA al formato del frontend (fallback)."""
    return {
        "numero_resolucion": str(datos.get("numero_formulario") or num_resolucion),
        "prefijo": datos.get("prefijo") or "",
        "numero_inicial": str(datos.get("desde_numero") or 0),
        "numero_final": str(datos.get("hasta_numero") or 0),
        "fecha_expedicion": datos.get("fecha_expedicion") or "",
        "vigencia_meses": str(datos.get("vigencia") or 0),
        "clave_tecnica": "",
        "fecha_hasta": datos.get("fecha_hasta") or "",
        "modalidad": datos.get("modalidad") or "",
        "tipo_solicitud": datos.get("tipo_solicitud") or "",
    }
