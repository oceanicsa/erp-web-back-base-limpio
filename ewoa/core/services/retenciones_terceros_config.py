"""
Flags de retención en Configuración → Terceros (``configuracion`` tenant).
"""

from __future__ import annotations

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento

CONFIG_FV_NO_MOSTRAR_RETENCIONES = "tercero_fv_no_mostrar_retenciones"
CONFIG_FV_NO_CALCULAR_RETENCIONES = "tercero_fv_no_calcular_retenciones"
CONFIG_FC_NO_CALCULAR_RETENCIONES = "tercero_fc_no_calcular_retenciones"


def fv_no_mostrar_retenciones_config() -> bool:
    """True: ocultar retenciones en tooltip e impresión de FV.

    Default ``False`` si no hay fila (empresas existentes siguen mostrando).
    """
    return ConfiguracionGeneral.get_bool(
        CONFIG_FV_NO_MOSTRAR_RETENCIONES,
        default=False,
    )


def debe_omitir_calculo_retenciones_automaticas(documento: Documento) -> bool:
    """
    True si la empresa desactivó el cálculo automático para FV o FC.
    """
    tipo = getattr(documento, "tipo_de_documento", None)
    clase = getattr(tipo, "clase_documento", None)
    if clase == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        return ConfiguracionGeneral.get_bool(
            CONFIG_FV_NO_CALCULAR_RETENCIONES,
            default=False,
        )
    if clase == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
        return ConfiguracionGeneral.get_bool(
            CONFIG_FC_NO_CALCULAR_RETENCIONES,
            default=False,
        )
    return False


def fv_ocultar_retenciones_en_impresion(documento: Documento) -> bool:
    if not _es_factura_venta(documento):
        return False
    return fv_no_mostrar_retenciones_config()


def _es_factura_venta(documento: Documento) -> bool:
    tipo = getattr(documento, "tipo_de_documento", None)
    if tipo is None:
        return False
    return tipo.clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA
