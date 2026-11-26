"""
Orquestación de interfaz CxC/CxP al pagar o cerrar edición de documentos.
"""

# pylint: disable=protected-access

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict

from ewoa.cxc.services.documento_interfaz_cxc_service import DocumentoInterfazCxcService
from ewoa.cxp.services.documento_interfaz_cxp_service import DocumentoInterfazCxpService
from ewoa.inventory.models.documentos import Documento

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_PATCHED = False


def _aplicar_notas_en_factura_origen(
    user: "AbstractUser", documento: Documento, data: Dict[str, Any]
) -> Dict[str, Any]:
    svc_cxc = DocumentoInterfazCxcService()
    cxc_origen = svc_cxc.aplicar_nota_en_cartera_desde_factura_origen(
        user, documento.id
    )
    if cxc_origen.get("aplica"):
        data["aplica"] = True
        data["cxc_nota_en_factura_origen"] = cxc_origen

    svc_cxp = DocumentoInterfazCxpService()
    cxp_origen = svc_cxp.aplicar_nota_en_cartera_desde_factura_origen(
        user, documento.id
    )
    if cxp_origen.get("aplica"):
        data["aplica"] = True
        data["cxp_nota_en_factura_origen"] = cxp_origen

    return data


def patch_interfazar_cxc_cxp_si_aplica() -> None:
    """
    Extiende DocumentoService con notas en cartera de factura origen.
    """
    global _PATCHED  # pylint: disable=global-statement
    if _PATCHED:
        return

    from ewoa.inventory.services.documento_services import DocumentoService

    original: Callable[..., Dict[str, Any]] = (
        DocumentoService._interfazar_cxc_cxp_si_aplica
    )

    def _interfazar_con_notas_en_origen(
        user: "AbstractUser", documento: Documento
    ) -> Dict[str, Any]:
        data = original(user, documento)
        return _aplicar_notas_en_factura_origen(user, documento, data)

    DocumentoService._interfazar_cxc_cxp_si_aplica = staticmethod(
        _interfazar_con_notas_en_origen
    )
    _PATCHED = True
