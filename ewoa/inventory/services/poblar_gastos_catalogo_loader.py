"""Población del catálogo de gastos y conceptos de retención sugeridos."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from django.db import connections, transaction
from django.db.models import Q
from django.utils import timezone

from ewoa.inventory.data.gastos_catalogo_defaults import (
    ANIO_CONCEPTO_VIGENCIA,
    CATEGORIAS_GASTO,
    CODIGOS_GASTOS_SEED_ANTERIOR,
    CUENTAS_PUC_RETENCION_GASTO_PLACEHOLDER,
    GASTOS_CATALOGO,
    GastoCatalogoSeed,
)


@dataclass
class ResultadoPoblacionGastos:
    categorias: int = 0
    gastos_creados: int = 0
    gastos_actualizados: int = 0
    gastos_desactivados: int = 0
    gastos_eliminados: int = 0
    conceptos_asignados: int = 0
    conceptos_actualizados: int = 0
    conceptos_eliminados: int = 0
    advertencias: list[str] = field(default_factory=list)


def _manager(model, using: str | None, apps=None):
    mgr = model.objects
    if using:
        mgr = mgr.using(using)
    return mgr


def _tabla_existe(using: str, tabla: str) -> bool:
    return tabla in connections[using].introspection.table_names()


def _model(apps, label: str, name: str):
    if apps is not None:
        return apps.get_model(label, name)
    from django.apps import apps as django_apps

    return django_apps.get_model(label, name)


def _gasto_tiene_movimientos(gasto, gd_mgr) -> bool:
    return gd_mgr.filter(gasto_id=gasto.pk).exists()


def _nombre_archivado_gasto(gasto) -> str:
    """Nombre único para gastos históricos que conservan movimientos."""
    sufijo = f" [{gasto.codigo}]"
    base = gasto.nombre
    if base.endswith(sufijo):
        return base
    if " [" in base:
        base = base.rsplit(" [", 1)[0]
    return f"{base}{sufijo}"


def _archivar_o_eliminar_gasto(
    gasto,
    gasto_mgr,
    gd_mgr,
    resultado: ResultadoPoblacionGastos,
    *,
    renombrar_si_inactivo: bool = False,
) -> None:
    if _gasto_tiene_movimientos(gasto, gd_mgr):
        updates: dict[str, Any] = {}
        if gasto.activo:
            updates["activo"] = False
            resultado.gastos_desactivados += 1
        if renombrar_si_inactivo:
            nombre_archivo = _nombre_archivado_gasto(gasto)
            if gasto.nombre != nombre_archivo:
                updates["nombre"] = nombre_archivo
        if updates:
            updates["updated_at"] = timezone.now()
            gasto_mgr.filter(pk=gasto.pk).update(**updates)
    else:
        gasto_mgr.filter(pk=gasto.pk).delete()
        resultado.gastos_eliminados += 1


def _liberar_gastos_que_bloquean_catalogo_v2(
    gasto_mgr,
    gd_mgr,
    *,
    codigos_nuevos: set[str],
    nombres_nuevos: set[str],
    resultado: ResultadoPoblacionGastos,
) -> None:
    """
    Elimina o archiva gastos cuyo código (seed 0077) o nombre choca con el catálogo v2.

    Debe ejecutarse **antes** del upsert: ``ttp_gastos.nombre`` es único y los ítems
    v2 reutilizan los mismos nombres con códigos G000101+.
    """
    bloqueadores = gasto_mgr.exclude(codigo__in=codigos_nuevos).filter(
        Q(nombre__in=nombres_nuevos) | Q(codigo__in=CODIGOS_GASTOS_SEED_ANTERIOR)
    )
    for gasto in bloqueadores:
        _archivar_o_eliminar_gasto(
            gasto,
            gasto_mgr,
            gd_mgr,
            resultado,
            renombrar_si_inactivo=True,
        )


def _obtener_cuenta_puc(codigo: str, PlanDeCuentas, *, using: str | None):
    qs = PlanDeCuentas.objects
    if using:
        qs = qs.using(using)
    return qs.filter(cuenta_contable=codigo, activo=True).first()


def _resolver_concepto(
    texto: str | None,
    ConceptoRetencion,
    *,
    using: str | None,
    anio: int = ANIO_CONCEPTO_VIGENCIA,
):
    if not texto:
        return None
    qs = ConceptoRetencion.objects
    if using:
        qs = qs.using(using)
    concepto = qs.filter(concepto=texto, anio=anio).first()
    if concepto:
        return concepto
    return qs.filter(concepto__iexact=texto.strip(), anio=anio).first()


def poblar_gastos_catalogo(
    *,
    using: str | None = None,
    apps=None,
    asignar_conceptos: bool = False,
    force_conceptos: bool = False,
) -> ResultadoPoblacionGastos:
    """
      Reemplaza el catálogo maestro de gastos (seed HU-01 v2).

      - Upsert de categorías y gastos del tuple ``GASTOS_CATALOGO``.
      - Gastos del seed 0077 que ya no aplican: inactivar si tienen movimiento,
        si no eliminar.
    - Opcional: crea/actualiza ``GastoRetencionCuentaContable`` con el concepto
        sugerido (requiere conceptos 2026 en tenant y PUC placeholder).
    """
    CategoriaGasto = _model(apps, "inventory", "CategoriaGasto")
    Gasto = _model(apps, "inventory", "Gasto")
    GastoDocumento = _model(apps, "inventory", "GastoDocumento")

    resultado = ResultadoPoblacionGastos()
    if apps is not None and not using:
        raise ValueError(
            "poblar_gastos_catalogo en migración requiere "
            "using=schema_editor.connection.alias"
        )
    if using and not _tabla_existe(using, "ttp_gastos"):
        if apps is not None and using == "default":
            return resultado
        raise RuntimeError(
            f"La tabla ttp_gastos no existe en la BD {using!r}. "
            "Aplique la migración inventory.0077 antes de poblar el catálogo v2."
        )

    codigos_nuevos = {g.codigo for g in GASTOS_CATALOGO}
    nombres_nuevos = {g.nombre for g in GASTOS_CATALOGO}

    atomic_kwargs = {"using": using} if using else {}
    with transaction.atomic(**atomic_kwargs):
        cat_mgr = _manager(CategoriaGasto, using, apps)
        cats: dict[str, Any] = {}
        for codigo, nombre in CATEGORIAS_GASTO:
            cat, created = cat_mgr.get_or_create(
                codigo=codigo,
                defaults={"nombre": nombre, "activo": True},
            )
            if not created and (cat.nombre != nombre or not cat.activo):
                cat_mgr.filter(pk=cat.pk).update(
                    nombre=nombre,
                    activo=True,
                    updated_at=timezone.now(),
                )
                cat.nombre = nombre
                cat.activo = True
            cats[codigo] = cat
            if created:
                resultado.categorias += 1

        gasto_mgr = _manager(Gasto, using, apps)
        gd_mgr = _manager(GastoDocumento, using, apps)

        _liberar_gastos_que_bloquean_catalogo_v2(
            gasto_mgr,
            gd_mgr,
            codigos_nuevos=codigos_nuevos,
            nombres_nuevos=nombres_nuevos,
            resultado=resultado,
        )

        for seed in GASTOS_CATALOGO:
            gasto, created = gasto_mgr.update_or_create(
                codigo=seed.codigo,
                defaults={
                    "nombre": seed.nombre,
                    "categoria": cats.get(seed.categoria_codigo),
                    "activo": True,
                },
            )
            if created:
                resultado.gastos_creados += 1
            else:
                resultado.gastos_actualizados += 1

        # Inactivar otros gastos huérfanos (fuera del catálogo v2).
        for gasto in gasto_mgr.exclude(codigo__in=codigos_nuevos).filter(activo=True):
            _archivar_o_eliminar_gasto(gasto, gasto_mgr, gd_mgr, resultado)

        if asignar_conceptos:
            _asignar_conceptos_retencion(
                seeds=GASTOS_CATALOGO,
                using=using,
                apps=apps,
                force=force_conceptos,
                resultado=resultado,
            )

    return resultado


def _asignar_conceptos_retencion(
    *,
    seeds: tuple[GastoCatalogoSeed, ...],
    using: str | None,
    apps,
    force: bool,
    resultado: ResultadoPoblacionGastos,
) -> None:
    from ewoa.contabilidad.services.poblar_gasto_cuenta_contable_loader import (
        cuentas_retencion_por_codigo_gasto,
    )

    Gasto = _model(apps, "inventory", "Gasto")
    ConceptoRetencion = _model(apps, "contabilidad", "ConceptoRetencion")
    PlanDeCuentas = _model(apps, "contabilidad", "PlanDeCuentas")
    GastoRetencion = _model(apps, "contabilidad", "GastoRetencionCuentaContable")

    # Fallback si el gasto no está en el diagrama de cuentas.
    cuentas_fallback: dict[str, Any] = {}
    for campo, codigo in CUENTAS_PUC_RETENCION_GASTO_PLACEHOLDER.items():
        cuenta = _obtener_cuenta_puc(codigo, PlanDeCuentas, using=using)
        if cuenta is None:
            resultado.advertencias.append(
                f"No se encontró cuenta PUC {codigo}; no se asignarán conceptos."
            )
            return
        cuentas_fallback[campo] = cuenta

    gasto_mgr = _manager(Gasto, using, apps)
    regla_mgr = _manager(GastoRetencion, using, apps)

    for seed in seeds:
        gasto = gasto_mgr.filter(codigo=seed.codigo).first()
        if gasto is None:
            resultado.advertencias.append(
                f"Gasto {seed.codigo} no existe; omitido concepto."
            )
            continue

        regla = regla_mgr.filter(gasto_id=gasto.pk).first()

        if not seed.concepto_retencion:
            if regla is not None:
                regla_mgr.filter(pk=regla.pk).delete()
                resultado.conceptos_eliminados += 1
            continue

        concepto = _resolver_concepto(
            seed.concepto_retencion,
            ConceptoRetencion,
            using=using,
        )
        if concepto is None:
            resultado.advertencias.append(
                f"[{seed.nombre}] Concepto no encontrado: {seed.concepto_retencion!r}"
            )
            continue

        cuentas_plantilla = cuentas_retencion_por_codigo_gasto(seed.codigo, using=using)
        if cuentas_plantilla is None:
            resultado.advertencias.append(
                f"[{seed.nombre}] Sin cuentas de retención en diagrama; "
                "se usan placeholders."
            )
            cuentas = cuentas_fallback
        else:
            cuentas = cuentas_plantilla

        if regla is None:
            regla_mgr.create(
                gasto_id=gasto.pk,
                concepto_retencion_id=concepto.pk,
                **cuentas,
            )
            resultado.conceptos_asignados += 1
        elif force or regla.concepto_retencion_id != concepto.pk:
            regla_mgr.filter(pk=regla.pk).update(
                concepto_retencion_id=concepto.pk,
                **{f"{k}_id": v.pk for k, v in cuentas.items()},
                updated_at=timezone.now(),
            )
            resultado.conceptos_actualizados += 1
