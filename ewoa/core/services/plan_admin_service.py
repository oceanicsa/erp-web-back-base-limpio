"""
Plan y suscripción on-prem (sin BD ni API de erp-web-admin-back).
"""

from __future__ import annotations

import logging
from typing import Optional

from ewoa.core.models.suscriptor import SuscriptorEmpresa

logger = logging.getLogger(__name__)

MODULO_DISPLAY = {
    1: "Facturación",
    2: "CxC",
    3: "CxP",
    4: "POS",
    5: "Contabilidad",
    6: "Nómina",
}

DEFAULT_CANTIDAD_BODEGAS_PLAN = 999
BODEGAS_PLAN_BASE = DEFAULT_CANTIDAD_BODEGAS_PLAN
CONFIG_PLAN_SUSCRIPCION_DIAS_RETENCION = "plan_suscripcion_dias_retencion"
DEFAULT_DIAS_RETENCION = 45
ESTADO_USUARIOS_ADICIONALES_ACTIVO = 1
ESTADO_BODEGAS_ADICIONALES_ACTIVO = 1
ESTADO_RENOVACION_ACTIVO = 1
ESTADO_RENOVACION_EXPIRADO = 2
ESTADO_RENOVACION_INACTIVO = 3
ESTADO_RENOVACION_CANCELADO = 9

ESTADO_RENOVACION_DISPLAY = {
    ESTADO_RENOVACION_ACTIVO: "Activo",
    ESTADO_RENOVACION_EXPIRADO: "Expirado",
    ESTADO_RENOVACION_INACTIVO: "Inactivo",
    ESTADO_RENOVACION_CANCELADO: "Cancelado",
}

_ON_PREM_MODULES = [
    {"modulo": mid, "display": MODULO_DISPLAY[mid]} for mid in sorted(MODULO_DISPLAY)
]

_ON_PREM_PLAN = {
    "id": 1,
    "titulo": "On-Prem",
    "es_plan_prueba": False,
    "is_trial": False,
    "estado": ESTADO_RENOVACION_ACTIVO,
    "estado_display": "Activo",
    "cantidad_usuarios": 9999,
    "cantidad_bodegas": DEFAULT_CANTIDAD_BODEGAS_PLAN,
    "cantidad_bodegas_total": DEFAULT_CANTIDAD_BODEGAS_PLAN,
    "cantidad_folios_iniciales": 999_999,
    "modulos": _ON_PREM_MODULES,
    "features": [
        "impresion_directa",
        "facturacion",
        "contabilidad",
        "nomina",
        "marketing",
    ],
}


def _get_admin_connection_name() -> Optional[str]:
    return "default"


def _get_certificado_digital_alerta(_cursor, empresa_id: int) -> Optional[dict]:
    return None


def get_plan_suscripcion_from_admin(empresa_id: int) -> Optional[dict]:
    empresa = (
        SuscriptorEmpresa.objects.filter(pk=empresa_id)
        .select_related("ciudad__zona__pais", "regimen")
        .first()
    )
    if not empresa:
        return None

    pais_uuid = None
    try:
        if empresa.ciudad_id and empresa.ciudad:
            zona = empresa.ciudad.zona
            if zona is not None:
                pais = zona.pais
                if pais is not None:
                    pais_uuid = getattr(pais, "uuid", None)
    except Exception:
        pass

    plan = dict(_ON_PREM_PLAN)
    certificado_digital = _get_certificado_digital_alerta(None, empresa_id)

    return {
        "id": empresa.id,
        "nit": empresa.nit,
        "razon_social": empresa.razon_social,
        "es_empresa_principal": empresa.es_empresa_principal,
        "pais_uuid": str(pais_uuid) if pais_uuid else None,
        "estado_renovacion": ESTADO_RENOVACION_ACTIVO,
        "estado_renovacion_display": ESTADO_RENOVACION_DISPLAY[ESTADO_RENOVACION_ACTIVO],
        "plan_suscripcion": plan,
        "dias_retencion_cuenta_inactiva": DEFAULT_DIAS_RETENCION,
        "certificado_digital_cobro_habilitado": False,
        "impresion_directa_cobro_habilitado": False,
        "certificado_digital": certificado_digital,
        "plan_onboarding_resuelto": True,
        "requiere_modal_seleccion_plan": False,
        "en_mora": False,
        "dias_en_mora": 0,
        "mostrar_aviso_mora": False,
    }