"""
Resolución de cuentas PUC para egresos CxP (descuentos, retenciones, conceptos).
"""

from __future__ import annotations

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.config_conceptos_cxp import ConfigConceptosCxpEmpresa
from ewoa.contabilidad.services.motor_reglas_contables.cxc_recibo_parametros_v1 import (
    acumular_conceptos_detalle_recibo,
    acumular_devoluciones_nc_documento,
    resolver_cuenta_devoluciones_nc,
)

__all__ = [
    "acumular_conceptos_detalle_egreso",
    "acumular_devoluciones_nc_documento",
    "obtener_cuenta_ajuste_al_peso_cxp",
    "obtener_cuenta_anticipo_proveedor_cxp",
    "resolver_cuenta_devoluciones_nc_cxp",
]

acumular_conceptos_detalle_egreso = acumular_conceptos_detalle_recibo
resolver_cuenta_devoluciones_nc_cxp = resolver_cuenta_devoluciones_nc


def obtener_cuenta_ajuste_al_peso_cxp() -> int:
    registro = ConfigConceptosCxpEmpresa.objects.filter(registro_unico=True).first()
    cuenta = getattr(registro, "cuenta_ajuste_al_peso", None) if registro else None
    if cuenta is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_048",
            (
                "Falta la cuenta de ajuste al peso en Contabilidad → Parámetros → "
                "Cartera CxP (egresos)."
            ),
        )
    return int(cuenta.pk)


def obtener_cuenta_anticipo_proveedor_cxp() -> int:
    registro = ConfigConceptosCxpEmpresa.objects.filter(registro_unico=True).first()
    cuenta = getattr(registro, "cuenta_anticipo_proveedor", None) if registro else None
    if cuenta is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_049",
            (
                "Falta la cuenta de anticipos a proveedores en Contabilidad → "
                "Parámetros → Cartera CxP (egresos)."
            ),
        )
    return int(cuenta.pk)
