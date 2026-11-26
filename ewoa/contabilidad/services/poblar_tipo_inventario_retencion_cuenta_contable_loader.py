"""Carga retenciones por tipo de inventario (retefuente / reteICA)."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from ewoa.contabilidad.constants.tipo_inventario_retencion_cuenta_contable_defaults import (
    PLANTILLAS_RETENCION_TIPO_INVENTARIO,
    PlantillaRetencionTipoInventario,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.inventory.models.grupo import Grupo


def obtener_cuenta_puc(codigo: str, *, using: str | None = None):
    from ewoa.contabilidad.services.poblar_tipo_inventario_cuenta_contable_loader import (
        obtener_cuenta_puc as _obtener_cuenta_puc,
    )

    return _obtener_cuenta_puc(codigo, using=using)


@dataclass
class ResultadoPoblacionRetencion:
    creadas: int = 0
    actualizadas: int = 0
    omitidas: int = 0
    advertencias: list[str] = field(default_factory=list)


def _manager(model, using: str | None):
    return model.objects.using(using) if using else model.objects


def asegurar_grupo_producto(datos: dict, *, using: str | None = None) -> Grupo:
    descripcion = str(datos.get("descripcion") or "").strip() or "General"
    manager = _manager(Grupo, using)
    grupo, created = manager.get_or_create(
        descripcion=descripcion,
        defaults={"activo": True},
    )
    if not created and not grupo.activo:
        grupo.activo = True
        grupo.save(update_fields=["activo", "updated_at"])
    return grupo


def retenciones_tipo_inventario_ya_cargadas(*, using: str | None = None) -> bool:
    return _manager(TipoInventarioRetencionCuentaContable, using).count() >= len(
        PLANTILLAS_RETENCION_TIPO_INVENTARIO
    )


def _resolver_cuentas(
    plantilla: PlantillaRetencionTipoInventario,
    *,
    using: str | None,
) -> dict[str, PlanDeCuentas | None] | None:
    campos = {
        "cuenta_retefuente_declarante": plantilla.cuenta_retefuente_declarante,
        "cuenta_retefuente_no_declarante": plantilla.cuenta_retefuente_no_declarante,
        "cuenta_reteica_declarante": plantilla.cuenta_reteica_declarante,
        "cuenta_reteica_no_declarante": plantilla.cuenta_reteica_no_declarante,
    }
    resueltas: dict[str, PlanDeCuentas | None] = {}
    for campo, codigo in campos.items():
        if codigo is None:
            resueltas[campo] = None
            continue
        cuenta = obtener_cuenta_puc(codigo, using=using)
        if cuenta is None:
            return None
        resueltas[campo] = cuenta
    return resueltas


def poblar_tipo_inventario_retencion_cuenta_contable(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacionRetencion:
    """
    Crea o actualiza retenciones por grupo según plantillas activas.

    Por defecto ``PLANTILLAS_RETENCION_TIPO_INVENTARIO`` está vacío: el cliente
    parametriza. No crea grupos de producto ni cuentas asignadas.
    """
    resultado = ResultadoPoblacionRetencion()

    if not PLANTILLAS_RETENCION_TIPO_INVENTARIO:
        resultado.advertencias.append(
            "Sin plantillas de retención por grupo: el cliente parametriza "
            "(no se crean grupos ni cuentas por defecto)."
        )
        return resultado

    if retenciones_tipo_inventario_ya_cargadas(using=using) and not force:
        resultado.omitidas = len(PLANTILLAS_RETENCION_TIPO_INVENTARIO)
        resultado.advertencias.append(
            "Las retenciones por tipo de inventario ya existen. Use --force."
        )
        return resultado

    atomic_kwargs = {"using": using} if using else {}
    with transaction.atomic(**atomic_kwargs):
        for plantilla in PLANTILLAS_RETENCION_TIPO_INVENTARIO:
            cuentas = _resolver_cuentas(plantilla, using=using)
            if cuentas is None:
                resultado.advertencias.append(
                    f"[{plantilla.etiqueta}] Cuentas PUC incompletas."
                )
                continue

            grupo = asegurar_grupo_producto(
                plantilla.tipo_inventario_datos, using=using
            )
            _, created = _manager(
                TipoInventarioRetencionCuentaContable, using
            ).update_or_create(
                grupo=grupo,
                clase_documento=plantilla.clase_documento,
                defaults=cuentas,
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
