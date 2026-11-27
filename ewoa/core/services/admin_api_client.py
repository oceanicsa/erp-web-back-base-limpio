"""ERP base limpia: sin llamadas a erp-web-admin-back."""

from __future__ import annotations

from typing import Any, List, Optional

DEFAULT_TIMEOUT = 15


class AdminApiUnavailableError(RuntimeError):
    pass


def _base_url() -> str:
    return ""


def _admin_api_url(path: str) -> str:
    return ""


def _get_headers() -> dict:
    return {"Content-Type": "application/json", "Accept": "application/json"}


def _unlimited_cupo() -> dict[str, Any]:
    return {
        "activo": True,
        "limite": None,
        "consumo": 0,
        "disponibles": None,
        "puede_enviar": True,
    }


def list_planes(*_a, **_kw) -> List[dict]:
    return []


def cotizar_plan_suscripcion(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Planes SaaS no disponibles en on-prem.")


def get_provisioning_status(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Provisioning deshabilitado.")


def complete_provisioning_login(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Provisioning deshabilitado.")


def retry_provisioning(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Provisioning deshabilitado.")


def get_empresa_comercial(_empresa_id: int, **_kw) -> Optional[dict]:
    return None


def patch_empresa_comercial(_empresa_id: int, _payload: dict, **_kw) -> dict:
    raise AdminApiUnavailableError("Datos comerciales solo en BD local.")


def get_empresa_marketing_cupo(_empresa_id: int, **_kw) -> dict:
    return _unlimited_cupo()


def get_empresa_whatsapp_cupo(_empresa_id: int, **_kw) -> dict:
    return {**_unlimited_cupo(), "whatsapp_envios_activo": True}


def get_empresa_consultas_ia_config(_empresa_id: int, **_kw) -> Optional[dict]:
    return {"activo": True, "limite_mensual": None}


def get_empresa_informe_ia_cupo(_empresa_id: int, **_kw) -> dict:
    return _unlimited_cupo()


def get_empresa_consultas_dian_cupo(_empresa_id: int, **_kw) -> dict:
    return _unlimited_cupo()


def get_empresa_correo_documento_cupo(_empresa_id: int, **_kw) -> dict:
    return _unlimited_cupo()


def confirmar_onboarding_plan_gratuito(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Onboarding SaaS no disponible.")


def registrar_onboarding_plan_suscribir(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Onboarding SaaS no disponible.")


def get_empresa_parametrizacion_agente_limite(_empresa_id: int, **_kw) -> dict:
    return {"parametrizacion_agente_limite_interacciones": None}


def get_empresa_cobro_moneda_config(*_a, **_kw) -> Optional[dict]:
    return None


def patch_empresa_cobro_moneda_config(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Cobro moneda solo on-prem local.")


def get_datos_facturacion_estado(*_a, **_kw) -> Optional[dict]:
    return None


def patch_datos_facturacion(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Datos facturación SaaS no disponibles.")


def consultar_dian_datos_facturacion(*_a, **_kw) -> dict:
    raise AdminApiUnavailableError("Consulta DIAN vía admin no disponible.")


def activar_impresion_directa_gratis_en_admin(*_a, **_kw) -> dict:
    return {"ok": True}