"""Población de cuentas contables por gasto (FC) + INC global."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from ewoa.contabilidad.constants.gasto_cuenta_contable_defaults import (
    CUENTA_IMPUESTO_CONSUMO_GASTOS,
    CUENTA_RETEICA_GASTOS,
    GASTOS_CUENTA_CONTABLE,
    GASTOS_CUENTA_POR_CODIGO,
    GastoCuentaPlantilla,
)
from ewoa.contabilidad.models.gasto_cuenta_contable import (
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
)
from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.poblar_tipo_inventario_cuenta_contable_loader import (
    obtener_cuenta_puc,
)
from ewoa.inventory.models.gasto import Gasto


@dataclass
class ResultadoPoblacionGastoCuenta:
    creadas: int = 0
    actualizadas: int = 0
    retenciones_actualizadas: int = 0
    impuesto_consumo: bool = False
    omitidas: int = 0
    advertencias: list[str] = field(default_factory=list)


def _manager(model, using: str | None):
    return model.objects.using(using) if using else model.objects


def resolver_cuentas_retefuente(
    codigo: str,
    *,
    using: str | None = None,
) -> tuple[PlanDeCuentas | None, PlanDeCuentas | None]:
    """
    Resuelve retefuente declarante / no declarante.

    Si existen ``{codigo}01`` y ``{codigo}02``, las usa; si no, la misma cuenta
    (o primer detalle bajo el prefijo) para ambos.
    """
    decl = obtener_cuenta_puc(f"{codigo}01", using=using)
    no_decl = obtener_cuenta_puc(f"{codigo}02", using=using)
    if decl is not None and no_decl is not None:
        return decl, no_decl

    base = obtener_cuenta_puc(codigo, using=using)
    return base, base


def cuentas_retencion_para_plantilla(
    plantilla: GastoCuentaPlantilla,
    *,
    using: str | None = None,
) -> dict[str, PlanDeCuentas] | None:
    """Cuentas RF/RI para crear/actualizar ``GastoRetencionCuentaContable``."""
    if not plantilla.cuenta_retefuente:
        return None

    rf_decl, rf_no = resolver_cuentas_retefuente(
        plantilla.cuenta_retefuente, using=using
    )
    reteica = obtener_cuenta_puc(CUENTA_RETEICA_GASTOS, using=using)
    if rf_decl is None or rf_no is None or reteica is None:
        return None

    return {
        "cuenta_retefuente_declarante": rf_decl,
        "cuenta_retefuente_no_declarante": rf_no,
        "cuenta_reteica_declarante": reteica,
        "cuenta_reteica_no_declarante": reteica,
    }


def gasto_cuenta_ya_cargada(*, using: str | None = None) -> bool:
    return (
        _manager(GastoCuentaContable, using).count() >= len(GASTOS_CUENTA_CONTABLE)
        and _manager(GastoImpuestoConsumoCuentaContable, using).exists()
    )


def poblar_gasto_cuenta_contable(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacionGastoCuenta:
    """Crea/actualiza cuentas de gasto+IVA, INC global y cuentas de retención."""
    resultado = ResultadoPoblacionGastoCuenta()

    if gasto_cuenta_ya_cargada(using=using) and not force:
        resultado.omitidas = len(GASTOS_CUENTA_CONTABLE)
        resultado.advertencias.append("Las cuentas por gasto ya existen. Use --force.")
        return resultado

    atomic_kwargs = {"using": using} if using else {}
    with transaction.atomic(**atomic_kwargs):
        cuenta_inc = obtener_cuenta_puc(CUENTA_IMPUESTO_CONSUMO_GASTOS, using=using)
        if cuenta_inc is None:
            resultado.advertencias.append(
                f"No se encontró cuenta PUC {CUENTA_IMPUESTO_CONSUMO_GASTOS} (INC)."
            )
        else:
            registro_inc = _manager(GastoImpuestoConsumoCuentaContable, using).first()
            if registro_inc is None:
                _manager(GastoImpuestoConsumoCuentaContable, using).create(
                    cuenta_contable=cuenta_inc
                )
                resultado.impuesto_consumo = True
            elif force or registro_inc.cuenta_contable_id != cuenta_inc.pk:
                registro_inc.cuenta_contable = cuenta_inc
                registro_inc.save(update_fields=["cuenta_contable", "updated_at"])
                resultado.impuesto_consumo = True

        for plantilla in GASTOS_CUENTA_CONTABLE:
            gasto = (
                _manager(Gasto, using)
                .filter(codigo=plantilla.codigo_gasto, activo=True)
                .first()
            )
            if gasto is None:
                resultado.advertencias.append(
                    f"[{plantilla.codigo_gasto}] Gasto no encontrado en catálogo."
                )
                continue

            cuenta_gasto = obtener_cuenta_puc(plantilla.cuenta_gasto, using=using)
            if cuenta_gasto is None:
                resultado.advertencias.append(
                    f"[{gasto.nombre}] Cuenta gasto {plantilla.cuenta_gasto} "
                    "no encontrada."
                )
                continue

            cuenta_iva = None
            if plantilla.cuenta_iva:
                cuenta_iva = obtener_cuenta_puc(plantilla.cuenta_iva, using=using)
                if cuenta_iva is None:
                    resultado.advertencias.append(
                        f"[{gasto.nombre}] Cuenta IVA {plantilla.cuenta_iva} "
                        "no encontrada."
                    )
                    continue

            _, created = _manager(GastoCuentaContable, using).update_or_create(
                gasto=gasto,
                defaults={
                    "cuenta_contable_gasto": cuenta_gasto,
                    "cuenta_contable_iva": cuenta_iva,
                },
            )
            if created:
                resultado.creadas += 1
            elif force:
                resultado.actualizadas += 1
            else:
                resultado.omitidas += 1

            cuentas_ret = cuentas_retencion_para_plantilla(plantilla, using=using)
            if cuentas_ret is None:
                if plantilla.cuenta_retefuente:
                    resultado.advertencias.append(
                        f"[{gasto.nombre}] No se resolvieron cuentas de retención "
                        f"({plantilla.cuenta_retefuente} / {CUENTA_RETEICA_GASTOS})."
                    )
                continue

            regla = (
                _manager(GastoRetencionCuentaContable, using)
                .filter(gasto_id=gasto.pk)
                .first()
            )
            if regla is None:
                # Sin fila aún (falta concepto): no se puede crear aquí
                # (concepto es obligatorio). Debe correr antes
                # ``poblar_gastos_catalogo --asignar-conceptos``.
                resultado.advertencias.append(
                    f"[{gasto.nombre}] Sin regla de retención; "
                    "ejecute poblar_gastos_catalogo --asignar-conceptos."
                )
                continue

            updates = {
                f"{campo}_id": cuenta.pk for campo, cuenta in cuentas_ret.items()
            }
            _manager(GastoRetencionCuentaContable, using).filter(pk=regla.pk).update(
                **updates,
                updated_at=timezone.now(),
            )
            resultado.retenciones_actualizadas += 1

    return resultado


def cuentas_retencion_por_codigo_gasto(
    codigo_gasto: str,
    *,
    using: str | None = None,
) -> dict[str, PlanDeCuentas] | None:
    """Usado por ``poblar_gastos_catalogo --asignar-conceptos``."""
    plantilla = GASTOS_CUENTA_POR_CODIGO.get(codigo_gasto)
    if plantilla is None:
        return None
    return cuentas_retencion_para_plantilla(plantilla, using=using)
