"""Carga cuentas contrapartida para recibos POS."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from ewoa.contabilidad.constants.pos_recibo_cuenta_contable_defaults import (
    POS_RECIBO_CUENTA_CONTABLE_DEFAULTS,
)
from ewoa.contabilidad.models.pos_recibo_cuenta_contable import PosReciboCuentaContable
from ewoa.contabilidad.services.poblar_tipo_inventario_cuenta_contable_loader import (
    obtener_cuenta_puc,
)


@dataclass
class ResultadoPoblacionPosRecibo:
    creadas: int = 0
    actualizadas: int = 0
    omitidas: int = 0
    advertencias: list[str] = field(default_factory=list)


def _manager(model, using: str | None):
    return model.objects.using(using) if using else model.objects


def poblar_pos_recibo_cuenta_contable(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacionPosRecibo:
    resultado = ResultadoPoblacionPosRecibo()
    existentes = _manager(PosReciboCuentaContable, using).count()
    if existentes >= len(POS_RECIBO_CUENTA_CONTABLE_DEFAULTS) and not force:
        resultado.omitidas = len(POS_RECIBO_CUENTA_CONTABLE_DEFAULTS)
        resultado.advertencias.append("Las cuentas POS recibo ya existen. Use --force.")
        return resultado

    atomic_kwargs = {"using": using} if using else {}
    with transaction.atomic(**atomic_kwargs):
        for tipo_recibo, codigo_cuenta in POS_RECIBO_CUENTA_CONTABLE_DEFAULTS:
            cuenta = obtener_cuenta_puc(codigo_cuenta, using=using)
            if cuenta is None:
                resultado.advertencias.append(
                    f"[POS tipo={tipo_recibo}] Cuenta PUC {codigo_cuenta} no encontrada."
                )
                continue
            _, created = _manager(PosReciboCuentaContable, using).update_or_create(
                tipo_recibo=tipo_recibo,
                defaults={"cuenta_contable": cuenta},
            )
            if created:
                resultado.creadas += 1
            elif force:
                resultado.actualizadas += 1
            else:
                resultado.omitidas += 1

    return resultado
