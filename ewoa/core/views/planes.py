"""
Vista API para consultar planes de suscripción (origen: erp-web-admin-back).
"""

import logging
from typing import Optional

import requests
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.services.correo_documento_envio_cupo_service import (
    obtener_cupo_correo_documento,
)
from ewoa.core.services.admin_api_client import cotizar_plan_suscripcion, list_planes
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.services.plan_admin_service import get_plan_suscripcion_from_admin
from ewoa.core.services.plan_validator import count_users_for_plan_limit
from ewoa.ia.services.quota_service import IaQuotaService
from ewoa.inventory.services.folio_resumen_service import (
    obtener_proximo_inc_folio_disponible,
    obtener_totales_folios,
)
from ewoa.inventory.services.whatsapp_cupo_service import obtener_cupo_whatsapp

logger = logging.getLogger(__name__)


class PlanSuscripcionListView(APIView):
    """
    Lista los planes de suscripción obtenidos desde erp-web-admin-back.
    Requiere usuario autenticado (token o sesión).
    GET /api/planes/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            planes = list_planes()
            return Response(planes, status=status.HTTP_200_OK)
        except ValueError as e:
            logger.warning("[Planes API] Configuración faltante: %s", e)
            return Response(
                {"detail": "Servicio de planes no configurado."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except requests.HTTPError as e:
            logger.warning("[Planes API] Error desde admin: %s", e)
            return Response(
                {"detail": "No se pudo obtener la lista de planes."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except requests.RequestException as e:
            logger.warning("[Planes API] Error de conexión al admin: %s", e)
            return Response(
                {"detail": "No se pudo conectar con el servicio de planes."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class PlanSuscripcionCotizarView(APIView):
    """
    Cotiza un plan con descuento comercial de la empresa (proxy a admin-back).

    POST /api/planes/cotizar/
    Body: { "plan": <id>, "modalidad": 1|2 }  (1=Mensual, 2=Anual)
    Usa empresa_id de la sesión del usuario autenticado.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"detail": "El usuario no tiene empresa asignada."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        plan_id = request.data.get("plan")
        modalidad = request.data.get("modalidad")
        if plan_id is None or modalidad is None:
            return Response(
                {"detail": "plan y modalidad son obligatorios."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            plan_id_int = int(plan_id)
            modalidad_int = int(modalidad)
        except (TypeError, ValueError):
            return Response(
                {"detail": "plan y modalidad deben ser enteros."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            promocion_id = request.data.get("promocion_id")
            promocion_id_int = None
            if promocion_id is not None and promocion_id != "":
                promocion_id_int = int(promocion_id)
            data = cotizar_plan_suscripcion(
                suscriptor_empresa_id=int(empresa_id),
                plan_id=plan_id_int,
                modalidad=modalidad_int,
                promocion_id=promocion_id_int,
            )
        except ValueError as e:
            logger.warning("[Planes Cotizar] Error de negocio: %s", e)
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except requests.HTTPError as e:
            logger.warning("[Planes Cotizar] Error HTTP admin: %s", e)
            return Response(
                {"detail": "No se pudo cotizar el plan."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except requests.RequestException as e:
            logger.warning("[Planes Cotizar] Error conexión admin: %s", e)
            return Response(
                {"detail": "No se pudo conectar con el servicio de cotización."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(data, status=status.HTTP_200_OK)


class FoliosDisponiblesListView(APIView):
    """
    Lista los folios disponibles para la empresa.
    Requiere usuario autenticado (token o sesión).
    GET /api/general/folios-disponibles/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"detail": "El usuario no tiene empresa asignada."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        db_name = get_company_db_name(empresa_id) or "default"
        try:
            totales = obtener_totales_folios(db_name)
            inc_folio = obtener_proximo_inc_folio_disponible(db_name)
            return Response(
                {
                    "folios_disponibles": totales.folios_disponibles,
                    "folios_adquiridos_totales": totales.folios_adquiridos_totales,
                    "folios_usados": totales.folios_adquiridos_totales
                    - totales.folios_disponibles,
                    "tiene_folios": inc_folio is not None,
                    "detail": (
                        "Folios disponibles."
                        if inc_folio
                        else "No hay folios disponibles."
                    ),
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.exception("Error al consultar folios disponibles: %s", e)
            return Response(
                {"detail": "Error al consultar folios disponibles."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class UsuariosPlanUsoView(APIView):
    """
    Uso de cupo de usuarios del plan (base + adicionales contratados).
    GET /api/general/usuarios-plan-uso/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"detail": "El usuario no tiene empresa asignada."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data_admin = get_plan_suscripcion_from_admin(int(empresa_id)) or {}
            plan = data_admin.get("plan_suscripcion") or {}
            usuarios_addon = data_admin.get("usuarios_adicionales") or {}
            usuarios_usados = count_users_for_plan_limit(int(empresa_id))

            base = int(plan.get("cantidad_usuarios") or 0)
            adicionales = int(usuarios_addon.get("cantidad_contratada") or 0)
            if base == 0:
                limite_total = None
            else:
                limite_total = base + adicionales

            return Response(
                {
                    "usuarios_usados": usuarios_usados,
                    "empresa_id": int(empresa_id),
                    "usuarios_limite_plan": None if base == 0 else base,
                    "usuarios_adicionales_contratados": adicionales,
                    "usuarios_limite_total": limite_total,
                    "usuarios_adicionales_fecha_renovacion": usuarios_addon.get(
                        "fecha_proxima_renovacion"
                    ),
                    "usuarios_adicionales_precio_unitario": usuarios_addon.get(
                        "precio_unitario_vigente"
                    ),
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.exception("Error al consultar uso de usuarios del plan: %s", e)
            return Response(
                {"detail": "Error al consultar uso de usuarios del plan."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class BodegasPlanUsoView(APIView):
    """
    Uso de cupo de bodegas: base (1) + adicionales contratadas vs bodegas activas.
    GET /api/common/bodegas-plan-uso/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from ewoa.core.services.plan_admin_service import DEFAULT_CANTIDAD_BODEGAS_PLAN
        from ewoa.core.services.plan_validator import count_bodegas_for_plan_limit

        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"detail": "El usuario no tiene empresa asignada."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data_admin = get_plan_suscripcion_from_admin(int(empresa_id)) or {}
            plan = data_admin.get("plan_suscripcion") or {}
            bodegas_addon = data_admin.get("bodegas_adicionales") or {}
            bodegas_usadas = count_bodegas_for_plan_limit()

            base = int(plan.get("cantidad_bodegas") or DEFAULT_CANTIDAD_BODEGAS_PLAN)
            adicionales = int(bodegas_addon.get("cantidad_contratada") or 0)
            limite_total = base + adicionales

            return Response(
                {
                    "bodegas_usadas": bodegas_usadas,
                    "empresa_id": int(empresa_id),
                    "bodegas_limite_plan": base,
                    "bodegas_adicionales_contratadas": adicionales,
                    "bodegas_limite_total": limite_total,
                    "bodegas_adicionales_fecha_renovacion": bodegas_addon.get(
                        "fecha_proxima_renovacion"
                    ),
                    "bodegas_adicionales_precio_unitario": bodegas_addon.get(
                        "precio_unitario_vigente"
                    ),
                    "plan_suscripcion": {
                        "cantidad_bodegas": plan.get("cantidad_bodegas", base),
                        "cantidad_bodegas_adicionales": plan.get(
                            "cantidad_bodegas_adicionales", adicionales
                        ),
                        "cantidad_bodegas_total": plan.get(
                            "cantidad_bodegas_total", limite_total
                        ),
                    },
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.exception("Error al consultar uso de bodegas del plan: %s", e)
            return Response(
                {"detail": "Error al consultar uso de bodegas del plan."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


def _serializar_cupo_envio(
    *,
    limite,
    consumo: int,
    disponibles,
    puede_enviar: bool,
    activo: Optional[bool] = None,
    vigencia_hasta: Optional[str] = None,
) -> dict:
    payload = {
        "limite": limite,
        "consumo": consumo,
        "disponibles": disponibles,
        "puede_enviar": puede_enviar,
    }
    if activo is not None:
        payload["activo"] = activo
    if vigencia_hasta:
        payload["vigencia_hasta"] = vigencia_hasta
    return payload


class AdicionalesEnvioCupoView(APIView):
    """
    Cupo mensual WhatsApp, correo PDF y OceanicIA (Mi plan / suscripción).
    GET /api/general/adicionales-envio-cupo/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"detail": "El usuario no tiene empresa asignada."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        db_name = get_company_db_name(empresa_id) or "default"
        try:
            cupo_wa = obtener_cupo_whatsapp(int(empresa_id), using_db=db_name)
            cupo_correo = obtener_cupo_correo_documento(
                int(empresa_id), using_db=db_name
            )
            estado_ia = IaQuotaService.obtener_estado(user=request.user)
            return Response(
                {
                    "whatsapp": _serializar_cupo_envio(
                        limite=cupo_wa.limite,
                        consumo=cupo_wa.consumo,
                        disponibles=cupo_wa.disponibles,
                        puede_enviar=cupo_wa.puede_enviar,
                        activo=cupo_wa.activo,
                    ),
                    "correo_documento": _serializar_cupo_envio(
                        limite=cupo_correo.limite,
                        consumo=cupo_correo.consumo,
                        disponibles=cupo_correo.disponibles,
                        puede_enviar=cupo_correo.puede_enviar,
                    ),
                    "oceanic_ia": _serializar_cupo_envio(
                        limite=estado_ia.limite_mensual,
                        consumo=estado_ia.consumo_periodo,
                        disponibles=estado_ia.disponibles,
                        puede_enviar=not estado_ia.bloqueado,
                        activo=estado_ia.habilitado,
                        vigencia_hasta=estado_ia.vigencia_hasta,
                    ),
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.exception("Error al consultar cupo adicionales envío: %s", e)
            return Response(
                {"detail": "Error al consultar cupo de envíos adicionales."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
