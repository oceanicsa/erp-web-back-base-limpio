"""IBC de la suspensión o licencia no remunerada (SLN)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ewoa.nomina.models import EstadoNominaChoices, NominaDetalle

DIAS_MES = Decimal("30")


def ibc_mensual_anterior(empleado_id: int, antes: date) -> Decimal | None:
    """IBC de 30 días tomado del último detalle liquidado antes de ``antes``."""
    detalle = (
        NominaDetalle.objects.filter(
            empleado_id=empleado_id,
            estado=EstadoNominaChoices.LIQUIDADA,
            encabezado__fecha_fin__lt=antes,
            ibc_empleado__isnull=False,
        )
        .order_by("-encabezado__fecha_fin", "-id")
        .first()
    )
    if detalle is None or not detalle.dias_netos:
        return None
    return (Decimal(detalle.ibc_empleado) / Decimal(detalle.dias_netos)) * DIAS_MES


def ibc_para_sln(
    empleado_id: int,
    fecha_inicio: date,
    dias: int,
    smlv: Decimal,
) -> Decimal:
    """Prorratea el último IBC. El piso es un SMMLV por los días de la novedad."""
    if dias <= 0:
        return Decimal("0")
    mensual = ibc_mensual_anterior(empleado_id, fecha_inicio)
    if mensual is None:
        mensual = smlv
    porcion = mensual * Decimal(dias) / DIAS_MES
    piso = smlv * Decimal(dias) / DIAS_MES
    if porcion < piso:
        return piso
    return porcion
