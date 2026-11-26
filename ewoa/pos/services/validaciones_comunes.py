"""
Validaciones comunes reutilizables en servicios POS.
"""

# pylint: disable=no-member

from __future__ import annotations

from datetime import date

from ewoa.common.errors.errores_tercero import (
    TerceroInactiveError,
    TerceroNotFoundError,
)
from ewoa.common.errors.errores_vendedor import (
    VendedorInactiveError,
    VendedorNotFoundError,
)
from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.models.control_diario import PosControlDiario


def periodo_de_fecha_esta_abierto(fecha: date) -> None:
    if not periodo_esta_abierto(fecha.year, fecha.month):
        raise DocumentoInvalidDataError(
            mensaje="No hay día aperturado.",
            solucion="Debe aperturar día antes de registrar operaciones.",
            error_code="CONDIA_007",
        )


def obtener_fecha_control_diario_aperturado_o_error(bodega_id: int) -> date:
    """
    Fecha del turno POS abierto para la bodega (misma regla que ítems / documentos en mesa).

    Raises:
        DocumentoInvalidDataError: Si no hay ``PosControlDiario`` aperturado para esa caja.
    """
    control = (
        PosControlDiario.objects.filter(bodega_id=bodega_id, esta_aperturado=True)
        .order_by("-fecha")
        .first()
    )
    if not control:
        raise DocumentoInvalidDataError(
            mensaje="No hay día aperturado.",
            solucion="Debe aperturar el día en control de caja POS antes de registrar recibos.",
            error_code="CONDIA_007",
        )
    return control.fecha


def exige_recibo_en_dia_aperturado_actual(bodega_id: int, fecha_recibo: date) -> None:
    """Solo se permiten altas/bajas sobre recibos del día que coincide con el turno abierto."""
    fecha_turno = obtener_fecha_control_diario_aperturado_o_error(bodega_id)
    if fecha_turno != fecha_recibo:
        raise DocumentoInvalidDataError(
            mensaje="El recibo no corresponde al día aperturado de la caja.",
            solucion=(
                "Solo puede modificar, anular o eliminar recibos del día de trabajo "
                "actualmente aperturado en control de caja."
            ),
            error_code="CONDIA_007",
        )


def get_bodega_existe_y_activa(bodega_id: int) -> Bodega:
    bodega = Bodega.objects.filter(id=bodega_id).first()
    if not bodega:
        raise BodegaNotFoundError()
    if not bodega.activo:
        raise PosSeccionBodegaBodegaInactivaError()
    return bodega


def get_tercero_activo(tercero_id: int) -> Tercero:
    tercero = Tercero.objects.filter(id=tercero_id).first()
    if not tercero:
        raise TerceroNotFoundError()
    if not tercero.activo:
        raise TerceroInactiveError()
    return tercero


def get_vendedor_activo(vendedor_id: int) -> Vendedores:
    vendedor = Vendedores.objects.filter(id=vendedor_id).first()
    if not vendedor:
        raise VendedorNotFoundError()
    if not vendedor.activo:
        raise VendedorInactiveError()
    return vendedor


def get_forma_pago_activa(forma_id: int) -> FormaDePago:
    forma_pago = FormaDePago.objects.filter(id=forma_id).first()
    if not forma_pago:
        raise FormaPagoNotFoundError()
    if not forma_pago.activo:
        raise FormaPagoInactiveError()
    return forma_pago
