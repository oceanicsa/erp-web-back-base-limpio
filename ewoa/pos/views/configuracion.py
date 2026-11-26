"""
GET /api/pos/configuracion/
Retorna configuración centralizada del POS: moneda, propina, bolsas, denominaciones.
"""

from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.pos.constants import (
    CONFIG_FACTURA_PAGO_TECLADO_NUMERICO,
    CONFIG_POS_PAGO_TECLADO_NUMERICO,
)
from ewoa.pos.services.proceso_diario_operacion_service import (
    ProcesoDiarioOperacionService,
)
from ewoa.pos_qr.services.qr_settings import (
    existe_forma_pago_qr,
    is_pasarela_wompi_lista,
    is_qr_orders_enabled,
    is_qr_pago_obligatorio,
    puede_activar_pago_obligatorio_qr,
)
from ewoa.utils.permissions import get_dynamic_permissions


class PosConfiguracionView(APIView):
    """Configuración del POS (lectura)."""

    permission_classes = [
        get_dynamic_permissions(["core.view_configuraciongeneral"], methods=["GET"])
    ]

    def get(self, request, *args, **kwargs):
        def _get_text(key, default=""):
            return ConfiguracionGeneral.get_text(key, default=default)

        propina_pct = ConfiguracionGeneral.get_int("pos_propina_porcentaje", default=10)
        if propina_pct is None:
            propina_pct = 10
        factura_propina_pct = ConfiguracionGeneral.get_int(
            "factura_propina_porcentaje", default=0
        )
        if factura_propina_pct is None:
            factura_propina_pct = 0
        domicilio_valor = ConfiguracionGeneral.get_int("pos_domicilio_valor", default=0)
        if domicilio_valor is None:
            domicilio_valor = 0

        tarifa_bolsa = ConfiguracionGeneral.get_int("tarifa_bolsa", default=0)
        if tarifa_bolsa is None:
            tarifa_bolsa = 0
        pos_tipo_documento = ConfiguracionGeneral.get_int(
            "pos_tipo_documento", default=0
        )
        if pos_tipo_documento is None:
            pos_tipo_documento = 0
        tipos_documento_ids_admitidos = ConfiguracionGeneral.get_int_csv_list(
            "pos_tipos_documento_admitidos"
        )

        denominaciones_str = _get_text(
            "pos_denominaciones_billetes",
            "2000,5000,10000,20000,50000,100000",
        )
        denominaciones = [
            int(d.strip()) for d in denominaciones_str.split(",") if d.strip().isdigit()
        ]

        return Response(
            {
                "data": {
                    "moneda_codigo": _get_text("pos_moneda_codigo", "COP"),
                    "moneda_locale": _get_text("pos_moneda_locale", "es-CO"),
                    "moneda_simbolo": _get_text("pos_moneda_simbolo", "$"),
                    "propina_porcentaje": propina_pct,
                    "factura_propina_porcentaje": factura_propina_pct,
                    "domicilio_valor": domicilio_valor,
                    "tarifa_bolsa": tarifa_bolsa,
                    "tipo_documento_id": pos_tipo_documento or None,
                    "tipos_documento_ids_admitidos": tipos_documento_ids_admitidos,
                    "denominaciones_billetes": denominaciones,
                    "impuesto_incluido_en_precio": ConfiguracionGeneral.empresa_impuesto_incluido_en_precio(),
                    "qr_pedidos_habilitados": is_qr_orders_enabled(),
                    "qr_pago_obligatorio": is_qr_pago_obligatorio(),
                    "qr_pasarela_wompi_lista": is_pasarela_wompi_lista(),
                    "qr_forma_pago_lista": existe_forma_pago_qr(),
                    "qr_puede_activar_pago_obligatorio": puede_activar_pago_obligatorio_qr(),
                    "formato_impresion_documento": (
                        ConfiguracionGeneral.pos_formato_impresion_documento()
                    ),
                    "pos_pago_teclado_numerico": ConfiguracionGeneral.get_bool(
                        CONFIG_POS_PAGO_TECLADO_NUMERICO,
                        default=True,
                    ),
                    "factura_pago_teclado_numerico": ConfiguracionGeneral.get_bool(
                        CONFIG_FACTURA_PAGO_TECLADO_NUMERICO,
                        default=False,
                    ),
                    **ProcesoDiarioOperacionService.payload_para_front(),
                }
            },
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
