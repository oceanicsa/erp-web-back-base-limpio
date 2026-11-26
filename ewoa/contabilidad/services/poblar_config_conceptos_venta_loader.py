"""Carga parametrización contable de conceptos de venta (propina, bolsa, domicilio, flete)."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from ewoa.contabilidad.constants.config_conceptos_venta_defaults import (
    PLANTILLAS_CONFIG_CONCEPTOS_VENTA,
)
from ewoa.contabilidad.models.config_conceptos_venta import ConfigConceptosVentaEmpresa
from ewoa.contabilidad.services.poblar_tipo_inventario_cuenta_contable_loader import (
    obtener_cuenta_puc,
)


@dataclass
class ResultadoPoblacionConceptosVenta:
    creado_registro: bool = False
    asignadas: int = 0
    omitidas: int = 0
    advertencias: list[str] = field(default_factory=list)


def _manager(model, using: str | None):
    return model.objects.using(using) if using else model.objects


def conceptos_venta_ya_cargados(*, using: str | None = None) -> bool:
    registro = (
        _manager(ConfigConceptosVentaEmpresa, using)
        .select_related(
            "cuenta_propina",
            "cuenta_bolsa",
            "cuenta_domicilio",
            "cuenta_flete",
        )
        .order_by("id")
        .first()
    )
    if registro is None:
        return False
    return all(
        getattr(registro, _campo_id_attr(plantilla.campo_modelo), None) is not None
        for plantilla in PLANTILLAS_CONFIG_CONCEPTOS_VENTA
    )


def _campo_id_attr(campo_modelo: str) -> str:
    return f"{campo_modelo}_id"


def poblar_config_conceptos_venta(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacionConceptosVenta:
    """Crea o actualiza cuentas de conceptos de venta según plantilla PUC."""
    resultado = ResultadoPoblacionConceptosVenta()

    if conceptos_venta_ya_cargados(using=using) and not force:
        resultado.omitidas = len(PLANTILLAS_CONFIG_CONCEPTOS_VENTA)
        resultado.advertencias.append(
            "Los conceptos de venta ya están parametrizados. Use --force."
        )
        return resultado

    atomic_kwargs = {"using": using} if using else {}
    with transaction.atomic(**atomic_kwargs):
        registro, created = _manager(ConfigConceptosVentaEmpresa, using).get_or_create(
            registro_unico=True, defaults={}
        )
        if created:
            resultado.creado_registro = True

        update_fields: list[str] = []
        for plantilla in PLANTILLAS_CONFIG_CONCEPTOS_VENTA:
            campo = plantilla.campo_modelo
            campo_id = _campo_id_attr(campo)
            if not force and getattr(registro, campo_id, None) is not None:
                resultado.omitidas += 1
                continue

            cuenta = obtener_cuenta_puc(plantilla.cuenta_contable, using=using)
            if cuenta is None:
                resultado.advertencias.append(
                    f"[{plantilla.etiqueta}] Cuenta PUC {plantilla.cuenta_contable} "
                    "no encontrada."
                )
                continue

            setattr(registro, campo, cuenta)
            update_fields.append(campo)
            resultado.asignadas += 1

        if update_fields:
            registro.save(update_fields=list(dict.fromkeys(update_fields)))

    if resultado.asignadas == 0 and not resultado.advertencias:
        resultado.advertencias.append("No se aplicó ningún cambio.")

    return resultado
