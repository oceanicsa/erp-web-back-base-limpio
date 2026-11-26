"""Carga del catálogo ctp_tipo_comprobante."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from ewoa.contabilidad.constants.tipos_comprobante_contabilidad_defaults import (
    PLANTILLAS_TIPOS_COMPROBANTE_CONTABILIDAD,
    PlantillaTipoComprobante,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante


@dataclass
class ResultadoPoblacionTiposComprobante:
    creados: int = 0
    actualizados: int = 0
    existentes: int = 0
    advertencias: list[str] = field(default_factory=list)


def _manager(db_alias: str | None):
    return (
        TipoComprobante.objects.using(db_alias) if db_alias else TipoComprobante.objects
    )


def _defaults_plantilla(plantilla: PlantillaTipoComprobante) -> dict:
    return {
        "descripcion": plantilla.descripcion,
        "clase_documento": plantilla.clase_documento,
        "activo": True,
        "cxc_recibo_de_caja": plantilla.cxc_recibo_de_caja,
        "cxp_comprobante_de_egreso": plantilla.cxp_comprobante_de_egreso,
        "pos_recibo_ingreso": plantilla.pos_recibo_ingreso,
        "pos_recibo_egreso": plantilla.pos_recibo_egreso,
    }


def _limpiar_flags_exclusivos(
    manager,
    plantilla: PlantillaTipoComprobante,
    *,
    registro_id: int,
) -> None:
    if plantilla.cxc_recibo_de_caja:
        manager.filter(cxc_recibo_de_caja=True).exclude(pk=registro_id).update(
            cxc_recibo_de_caja=False
        )
    if plantilla.cxp_comprobante_de_egreso:
        manager.filter(cxp_comprobante_de_egreso=True).exclude(pk=registro_id).update(
            cxp_comprobante_de_egreso=False
        )
    if plantilla.pos_recibo_ingreso:
        manager.filter(pos_recibo_ingreso=True).exclude(pk=registro_id).update(
            pos_recibo_ingreso=False
        )
    if plantilla.pos_recibo_egreso:
        manager.filter(pos_recibo_egreso=True).exclude(pk=registro_id).update(
            pos_recibo_egreso=False
        )


def _resolver_registro_plantilla(
    manager,
    plantilla: PlantillaTipoComprobante,
    *,
    force: bool,
    resultado: ResultadoPoblacionTiposComprobante,
) -> TipoComprobante | None:
    """
    Busca por código estándar; si no existe, reutiliza fila con la misma descripción
    (empresas que crearon tipos desde el front con código distinto a la plantilla).
    """
    por_codigo = manager.filter(codigo=plantilla.codigo).first()
    if por_codigo is not None:
        return por_codigo

    por_descripcion = manager.filter(descripcion=plantilla.descripcion).first()
    if por_descripcion is None:
        return None

    if por_descripcion.codigo != plantilla.codigo:
        codigo_ocupado = manager.filter(codigo=plantilla.codigo).exists()
        if codigo_ocupado:
            resultado.advertencias.append(
                f"No se pudo asignar código {plantilla.codigo} a "
                f"«{plantilla.descripcion}»: el código ya está en uso."
            )
            return por_descripcion
        if force:
            por_descripcion.codigo = plantilla.codigo
            por_descripcion.save(update_fields=["codigo", "updated_at"])
        else:
            resultado.advertencias.append(
                f"Existe «{plantilla.descripcion}» con código "
                f"{por_descripcion.codigo}; use --force para normalizar a "
                f"{plantilla.codigo}."
            )
    return por_descripcion


def poblar_tipos_comprobante_contabilidad(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacionTiposComprobante:
    resultado = ResultadoPoblacionTiposComprobante()
    manager = _manager(using)
    atomic_kwargs = {"using": using} if using else {}

    with transaction.atomic(**atomic_kwargs):
        for plantilla in PLANTILLAS_TIPOS_COMPROBANTE_CONTABILIDAD:
            defaults = _defaults_plantilla(plantilla)
            registro = _resolver_registro_plantilla(
                manager,
                plantilla,
                force=force,
                resultado=resultado,
            )
            if registro is None:
                registro = manager.create(codigo=plantilla.codigo, **defaults)
                _limpiar_flags_exclusivos(manager, plantilla, registro_id=registro.pk)
                resultado.creados += 1
                continue

            cambios = False
            if force:
                for campo, valor in defaults.items():
                    if getattr(registro, campo) != valor:
                        setattr(registro, campo, valor)
                        cambios = True
            else:
                if not registro.activo:
                    registro.activo = True
                    cambios = True
                for flag in (
                    "cxc_recibo_de_caja",
                    "cxp_comprobante_de_egreso",
                    "pos_recibo_ingreso",
                    "pos_recibo_egreso",
                ):
                    if getattr(plantilla, flag) and not getattr(registro, flag):
                        setattr(registro, flag, True)
                        cambios = True

            if cambios:
                registro.save()
                _limpiar_flags_exclusivos(manager, plantilla, registro_id=registro.pk)
                resultado.actualizados += 1
            else:
                resultado.existentes += 1

    return resultado
