"""Perfil de despliegue on-prem (menú y capacidades para el front)."""

from django.conf import settings


def _fe_enabled() -> bool:
    return bool(getattr(settings, "ERP_FACTURACION_ELECTRONICA_ENABLED", False))


def build_deployment_profile() -> dict:
    """Dict estable para GET /api/deployment-profile/."""
    single = bool(getattr(settings, "ERP_SINGLE_TENANT", True))
    fe = _fe_enabled()
    admin_on = bool(getattr(settings, "ERP_ADMIN_INTEGRATION_ENABLED", False))

    ui_visible = {
        "inventario_documentos": True,
        "pos": True,
        "cxc": True,
        "cxp": True,
        "terceros_productos": True,
        "informes_operativos": True,
        "dian": fe,
        "servicio_cliente": False,
        "conciliacion": False,
        "mesa_ayuda": False,
        "tienda_en_linea": False,
        "config_proceso_diario": False,
        "config_contabilidad_menu": False,
        "config_nomina": False,
        "conexion_erp_pyme": False,
        "facturas_correo_portal_pagos": False,
        "informes_pos_domicilios_saas": False,
        "informes_nomina_saas": False,
        "informes_contabilidad_saas": False,
        "suscripcion": False,
        "agente_ayudas": False,
        "centro_ayudas": False,
        "parametrizacion_saas": False,
        "cambiar_empresa": not single,
        "tutorial": False,
        "mi_cuenta_logros": False,
        "mi_cuenta_moneda_facturacion": False,
        "resoluciones_dian_ui": fe,
        "marketing_campanias": False,
        "woocommerce": False,
        "agenda": False,
    }

    return {
        "mode": "on_prem" if single else "saas",
        "single_tenant": single,
        "facturacion_electronica_habilitada": fe,
        "admin_integration_habilitada": admin_on,
        "ui_visible": ui_visible,
        "administracion": {
            "gestion_usuarios": single,
            "api_usuarios": "/api/all_users/",
            "rol_administrador": (
                "is_superuser | is_staff | grupo Administrador"
            ),
        },
    }