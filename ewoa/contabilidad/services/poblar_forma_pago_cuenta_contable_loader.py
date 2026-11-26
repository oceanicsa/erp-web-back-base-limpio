"""Carga cuentas contables por forma de pago (FC/FV)."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from ewoa.contabilidad.constants.forma_pago_cuenta_contable_defaults import (
    PLANTILLAS_FORMA_PAGO_CUENTA_CONTABLE,
    PlantillaFormaPagoCuenta,
)
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.services.poblar_tipo_inventario_cuenta_contable_loader import (
    obtener_cuenta_puc,
)
from ewoa.inventory.models.forma_pago import FormaDePago


@dataclass
class ResultadoPoblacionFormaPago:
    creadas: int = 0
    actualizadas: int = 0
    omitidas: int = 0
    advertencias: list[str] = field(default_factory=list)


def _manager(model, using: str | None):
    return model.objects.using(using) if using else model.objects


def formas_pago_cuenta_ya_cargadas(*, using: str | None = None) -> bool:
    return _manager(FormaPagoCuentaContable, using).count() >= len(
        PLANTILLAS_FORMA_PAGO_CUENTA_CONTABLE
    )


def _obtener_forma_pago(
    plantilla: PlantillaFormaPagoCuenta,
    *,
    using: str | None,
) -> FormaDePago | None:
    manager = _manager(FormaDePago, using)
    for descripcion in plantilla.forma_pago_busqueda:
        forma = manager.filter(descripcion__iexact=descripcion, activo=True).first()
        if forma is not None:
            return forma
    return None


def poblar_forma_pago_cuenta_contable(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacionFormaPago:
    """Crea o actualiza cuentas por forma de pago según el diagrama de negocio."""
    resultado = ResultadoPoblacionFormaPago()

    if formas_pago_cuenta_ya_cargadas(using=using) and not force:
        resultado.omitidas = len(PLANTILLAS_FORMA_PAGO_CUENTA_CONTABLE)
        resultado.advertencias.append(
            "Las cuentas por forma de pago ya existen. Use --force."
        )
        return resultado

    atomic_kwargs = {"using": using} if using else {}
    with transaction.atomic(**atomic_kwargs):
        for plantilla in PLANTILLAS_FORMA_PAGO_CUENTA_CONTABLE:
            forma = _obtener_forma_pago(plantilla, using=using)
            if forma is None:
                resultado.advertencias.append(
                    f"[{plantilla.etiqueta}] Forma de pago no encontrada "
                    f"({plantilla.forma_pago_busqueda[0]})."
                )
                continue

            cuenta = obtener_cuenta_puc(plantilla.cuenta_contable, using=using)
            if cuenta is None:
                resultado.advertencias.append(
                    f"[{plantilla.etiqueta}] Cuenta PUC {plantilla.cuenta_contable} "
                    "no encontrada."
                )
                continue

            _, created = _manager(FormaPagoCuentaContable, using).update_or_create(
                forma_pago=forma,
                clase_documento=plantilla.clase_documento,
                defaults={"cuenta_contable": cuenta},
            )
            if created:
                resultado.creadas += 1
            elif force:
                resultado.actualizadas += 1
            else:
                resultado.omitidas += 1

    if resultado.creadas == 0 and resultado.actualizadas == 0:
        if not resultado.advertencias:
            resultado.advertencias.append("No se aplicó ningún cambio.")

    return resultado
