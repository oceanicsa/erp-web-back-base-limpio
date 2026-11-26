"""
Helpers de interfaz contabilidad en documentos de inventario (HU-CTB-002).
"""

from __future__ import annotations

from typing import Any

from django.utils.translation import gettext as _

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    EN_PROCESO,
    ESTADOS_REENCOLABLES_CONTABILIDAD,
    INTERFAZADO,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.inventory.models.documentos import Documento, DocumentoPago
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import (
    ModoInterfazContabilidadChoices,
    TipoDocumento,
)
from ewoa.inventory.services.separado_documento_service import (
    SeparadoDocumentoService,
)


def tipo_documento_contabiliza_al_cerrar(tipo: TipoDocumento) -> bool:
    return (
        tipo.modo_interfaz_contabilidad
        == ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
    )


def tipo_documento_contabiliza_al_pagar(tipo: TipoDocumento) -> bool:
    return (
        tipo.modo_interfaz_contabilidad
        == ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
    )


def tipo_documento_requiere_interfaz_contabilidad(tipo: TipoDocumento) -> bool:
    return (
        tipo.modo_interfaz_contabilidad
        == ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
    )


def tipo_documento_efectivo_contabilidad(documento: Documento) -> TipoDocumento:
    """Tipo que define la interfaz contable del movimiento.

    Las NC (y derivados) heredan el modo del tipo de la factura origen cuando el propio
    tipo no tiene interfaz configurada.
    """
    tipo = documento.tipo_de_documento
    if tipo_documento_requiere_interfaz_contabilidad(tipo):
        return tipo
    origen_id = getattr(documento, "factura_origen_id", None)
    if not origen_id:
        return tipo
    origen = getattr(documento, "factura_origen", None)
    if origen is None:
        origen = (
            Documento.objects.select_related("tipo_de_documento")
            .filter(pk=origen_id)
            .first()
        )
    if origen is None:
        return tipo
    tipo_origen = origen.tipo_de_documento
    if tipo_documento_requiere_interfaz_contabilidad(tipo_origen):
        return tipo_origen
    return tipo


def documento_requiere_interfaz_contabilidad(documento: Documento) -> bool:
    return tipo_documento_requiere_interfaz_contabilidad(
        tipo_documento_efectivo_contabilidad(documento)
    )


def documento_contabiliza_al_cerrar(documento: Documento) -> bool:
    return tipo_documento_contabiliza_al_cerrar(
        tipo_documento_efectivo_contabilidad(documento)
    )


def documento_contabiliza_al_pagar(documento: Documento) -> bool:
    return tipo_documento_contabiliza_al_pagar(
        tipo_documento_efectivo_contabilidad(documento)
    )


def modo_interfaz_contabilidad_efectivo(documento: Documento) -> int:
    return int(
        tipo_documento_efectivo_contabilidad(documento).modo_interfaz_contabilidad
    )


def documento_tiene_detalle_contabilizable(documento: Documento) -> bool:
    """True si el documento tiene líneas que el motor puede contabilizar:

    productos, activos fijos (HU-AF-05) o gastos (HU-04).
    """
    if documento.documentos_items.exists():
        return True
    activos = getattr(documento, "activos_fijos_documento", None)
    if activos is not None and activos.exists():
        return True
    return GastoDocumento.objects.filter(documento_id=documento.id).exists()


def documento_tiene_asiento_ct_vigente(documento: Documento) -> bool:
    """
    True si hay comprobante CT no anulado enlazado al documento inventario.
    """
    if hasattr(documento, "tiene_asiento_contable"):
        return bool(documento.tiene_asiento_contable)
    return DocumentoCt.objects.filter(
        documento_inv_origen_id=documento.pk,
        anulado=False,
    ).exists()


def payload_estado_contabilizacion(documento: Documento) -> dict[str, Any]:
    """
    Etiquetas de contabilización para el historial de movimientos.
    """
    if SeparadoDocumentoService.es_documento_separado(documento):
        return {
            "estado_contabilizacion": "no_aplica",
            "estado_contabilizacion_desc": "",
            "puede_contabilizar": False,
        }

    if not documento_requiere_interfaz_contabilidad(documento):
        return {
            "estado_contabilizacion": "no_aplica",
            "estado_contabilizacion_desc": "",
            "puede_contabilizar": False,
        }

    tiene_asiento = documento_tiene_asiento_ct_vigente(documento)
    estado = documento.estado_interfaz_contabilidad
    if estado == INTERFAZADO or tiene_asiento:
        return {
            "estado_contabilizacion": "contabilizado",
            "estado_contabilizacion_desc": "Contabilizado",
            "puede_contabilizar": False,
        }

    # EN_PROCESO: permitir Contabilizar manual si la cola dejó el doc colgado
    # (publish fallido / fallo regla sin revertir estado).
    estados_contabilizables = ESTADOS_REENCOLABLES_CONTABILIDAD | {EN_PROCESO}
    vinculo_sep = Documento.objects.filter(
        documento_factura_separado_id=documento.pk
    ).exists() or DocumentoPago.objects.filter(
        documento_id=documento.pk,
        es_aplicacion_abono_separado=True,
    ).exists()
    fv_separado_en_edicion = documento.en_estado_edicion() and vinculo_sep
    edicion_permite_contabilizar = (
        not documento.en_estado_edicion() or fv_separado_en_edicion
    )
    puede = (
        not documento.anulado
        and edicion_permite_contabilizar
        and estado in estados_contabilizables
    )
    return {
        "estado_contabilizacion": "pendiente",
        "estado_contabilizacion_desc": _("Por contabilizar"),
        "puede_contabilizar": puede,
    }
