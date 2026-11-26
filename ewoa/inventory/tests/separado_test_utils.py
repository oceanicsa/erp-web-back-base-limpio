"""
Utilidades compartidas para tests del módulo Separados.
"""

from decimal import Decimal
from uuid import uuid4

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.separado_constants import (
    EstadoInventarioCompromisoChoices,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import SaldoProducto
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.tests.factories import TipoDocumentoFactory


def activar_validacion_existencias() -> None:
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="no_permitir_ventas_sin_existencias",
        defaults={"valor_booleano": True},
    )


def desactivar_validacion_existencias() -> None:
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="no_permitir_ventas_sin_existencias",
        defaults={"valor_booleano": False},
    )


def tipo_separado(**kwargs):
    codigo = kwargs.pop("codigo", f"SEP{uuid4().hex[:6].upper()}")
    defaults = {
        "codigo": codigo,
        "activo": True,
        "clase_documento": TipoDocumentoConstants.CLASE_SEPARADO_VENTA,
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "afecta_inventario": False,
        "compromete_inventario": True,
        "es_documento_electronico": False,
        "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_SI_MULTIPLE,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "det_req_descuento_porcentaje": CabReqTipoDocumentoChoices.SI_OPCIONAL,
        "det_req_descuento_dinero": CabReqTipoDocumentoChoices.SI_OPCIONAL,
    }
    defaults.update(kwargs)
    return TipoDocumentoFactory(**defaults)


def saldo_fisico(documento, bodega, producto, cantidad: str | Decimal) -> None:
    SaldoProducto.objects.create(
        anio=documento.fecha.year,
        mes=documento.fecha.month,
        bodega=bodega,
        producto=producto,
        saldo_total=Decimal(str(cantidad)),
        costo_total=Decimal("0"),
        ultimo_costo=Decimal("0"),
    )


ESTADO_COMPROMISO_ACTIVO = EstadoInventarioCompromisoChoices.ACTIVO
ESTADO_COMPROMISO_LIBERADO = EstadoInventarioCompromisoChoices.LIBERADO
ESTADO_COMPROMISO_CONSUMIDO = EstadoInventarioCompromisoChoices.CONSUMIDO
