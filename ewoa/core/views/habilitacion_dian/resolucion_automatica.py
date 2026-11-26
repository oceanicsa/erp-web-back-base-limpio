"""
View: Consultar resoluciones de facturación vía RPA (modo automático).

Endpoint: POST /habilitacion-dian/resoluciones/solicitar/

Flujo:
    1. Frontend envía credenciales DIAN + filtros opcionales.
    2. Django valida con ConsultarResolucionesSerializer.
    3. Se invoca al microservicio RPA (Node.js) que:
       a) Hace login en el portal MUISCA de la DIAN.
       b) Navega a la sección de Numeración de Facturación.
       c) Descarga el PDF de la resolución.
       d) Extrae datos del PDF (modalidad, prefijo, desde, hasta, etc.).
    4. Django guarda la resolución en BD (update_or_create).
    5. Se retorna la resolución al frontend.

Casos soportados:
    - Login "a nombre de un tercero" (modo_login='tercero')
    - Login propio (modo_login='propio')
    - Con/sin filtros de tipo_solicitud y rango de fechas
    - Verificación por correo electrónico (2FA DIAN)
"""

import logging
from datetime import date as date_type

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.serializers.habilitacion_dian import ConsultarResolucionesSerializer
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
LOG_PREFIX = "[habilitacion-dian][resolucion-rpa]"


class ConsultarResolucionesView(APIView):
    """
    POST: Login en DIAN → descarga PDF de resolución → extrae datos → guarda en BD.

    El RPA retorna:
        automation.data.datosResolucion = {
            numeroFormulario, modalidad, prefijo,
            desdeNumero, hastaNumero, tipoSolicitud,
            vigencia, fechaExpedicion, fechaHasta
        }
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # ── 1. Validar entrada ────────────────────────────────────────
        serializer = ConsultarResolucionesSerializer(data=request.data)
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

        logger.info(
            "%s Usuario %s solicita resoluciones (modo=%s, NIT=%s)",
            LOG_PREFIX,
            request.user,
            modo_login,
            nit_empresa or "(propio)",
        )

        # ── 2. Invocar RPA ────────────────────────────────────────────
        result = RPAHabilitacionService().consultar_resoluciones(
            nit_empresa=nit_empresa,
            cedula_representante=data["nit_representante"],
            password=data["password"],
            tipo_identificacion=data.get("tipo_identificacion", "13"),
            modo_login=modo_login,
            tipo_solicitud=data.get("tipo_solicitud"),
            fecha_desde=data.get("fecha_desde"),
            fecha_hasta=data.get("fecha_hasta"),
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
                result.get("message", "Error al consultar resoluciones"),
                http_status=gateway_status,
            )

        # ── 4. Procesar resultado del RPA ─────────────────────────────
        # El RPA puede devolver la respuesta en dos formatos:
        #   a) Envuelta: { automation: { success, message, data: { ... } } }
        #   b) Directa:  { success, message, data: { ... } }
        automation = result.get("automation", result)
        rpa_success = automation.get("success", False)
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
        # El RPA puede usar camelCase o snake_case
        datos_resolucion = (
            rpa_data.get("datosResolucion") or rpa_data.get("datos_resolucion") or {}
        )
        num_resolucion = (
            rpa_data.get("numResolucion") or rpa_data.get("num_resolucion") or ""
        )

        # ── 6. Guardar en BD ──────────────────────────────────────────
        resolucion_guardada = None
        if num_resolucion and datos_resolucion:
            resolucion_guardada = _guardar_resolucion_rpa(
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


def _get(datos: dict, *keys, default=None):
    """Busca la primera clave que exista en el dict (soporta camelCase y snake_case)."""
    for k in keys:
        v = datos.get(k)
        if v is not None:
            return v
    return default


def _guardar_resolucion_rpa(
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
    por el RPA del PDF de la DIAN.

    Soporta claves tanto en camelCase como en snake_case::

        numeroFormulario / numero_formulario
        modalidad
        prefijo
        desdeNumero / desde_numero
        hastaNumero / hasta_numero
        tipoSolicitud / tipo_solicitud
        vigencia
        fechaExpedicion / fecha_expedicion (YYYY-MM-DD)
        fechaHasta / fecha_hasta (YYYY-MM-DD)

    Returns:
        Instancia de Resolucion o None si falla.
    """
    try:
        numero = str(
            _get(datos, "numeroFormulario", "numero_formulario") or num_resolucion
        ).strip()
        if not numero:
            logger.warning("%s No se pudo determinar número de resolución", LOG_PREFIX)
            return None

        prefijo = (_get(datos, "prefijo", default="") or "").strip()[:5]
        desde = int(_get(datos, "desdeNumero", "desde_numero", default=0) or 0)
        hasta = int(_get(datos, "hastaNumero", "hasta_numero", default=0) or 0)
        vigencia = int(_get(datos, "vigencia", default=0) or 0)
        clave_tecnica = (
            _get(datos, "claveTecnica", "clave_tecnica", default="") or ""
        ).strip()[:250]

        fecha_exp = (
            _parsear_fecha(_get(datos, "fechaExpedicion", "fecha_expedicion"))
            or date_type.today()
        )
        fecha_hasta = _parsear_fecha(_get(datos, "fechaHasta", "fecha_hasta"))

        # Determinar tipo según tipoSolicitud del RPA
        tipo_sol = (
            _get(datos, "tipoSolicitud", "tipo_solicitud", default="") or ""
        ).upper()
        tipo = (
            TipoResolucionChoices.HABILITACIÓN
            if "HABIL" in tipo_sol
            else TipoResolucionChoices.AUTORIZACIÓN
        )

        resolucion, created = Resolucion.objects.using(using_db).update_or_create(
            numero_resolucion=numero,
            defaults={
                "prefijo_facturacion": prefijo,
                "factura_inicial": desde,
                "factura_final": hasta,
                "fecha_expedicion": fecha_exp,
                "vigencia": vigencia,
                "clave_tecnica": clave_tecnica,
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
        logger.exception("%s Error al guardar resolución del RPA: %s", LOG_PREFIX, exc)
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
    # La modalidad no se guarda en BD; la tomamos de los datos RPA si disponibles
    modalidad = ""
    if rpa_datos:
        modalidad = _get(rpa_datos, "modalidad", default="") or ""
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
        "numero_resolucion": str(
            _get(datos, "numeroFormulario", "numero_formulario") or num_resolucion
        ),
        "prefijo": _get(datos, "prefijo", default="") or "",
        "numero_inicial": str(
            _get(datos, "desdeNumero", "desde_numero", default=0) or 0
        ),
        "numero_final": str(_get(datos, "hastaNumero", "hasta_numero", default=0) or 0),
        "fecha_expedicion": _get(
            datos, "fechaExpedicion", "fecha_expedicion", default=""
        )
        or "",
        "vigencia_meses": str(_get(datos, "vigencia", default=0) or 0),
        "clave_tecnica": _get(datos, "claveTecnica", "clave_tecnica", default="") or "",
        "fecha_hasta": _get(datos, "fechaHasta", "fecha_hasta", default="") or "",
        "modalidad": _get(datos, "modalidad", default="") or "",
        "tipo_solicitud": _get(datos, "tipoSolicitud", "tipo_solicitud", default="")
        or "",
    }
