"""Carga parametrización contable por tipo de inventario (plantillas de negocio).

Tipos por defecto: Mercancía, Servicio y Materia prima. Plantillas FC: Mercancía y
Materia prima. FV: Mercancía y Servicio.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from ewoa.contabilidad.constants.tipo_inventario_cuenta_contable_defaults import (
    ACTIVO_FIJO_FACTURA_COMPRA,
    ACTIVO_FIJO_FACTURA_VENTA,
    HONORARIOS_FACTURA_COMPRA,
    MATERIA_PRIMA_FACTURA_COMPRA,
    MERCANCIA_FACTURA_COMPRA,
    MERCANCIA_FACTURA_VENTA,
    PLANTILLAS_FACTURA_COMPRA,
    PLANTILLAS_TIPO_INVENTARIO_CUENTA_CONTABLE,
    SERVICIO_FACTURA_COMPRA,
    SERVICIO_FACTURA_VENTA,
    PlantillaFacturaCompra,
    TarifaIvaPlantilla,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
    TipoInventarioTarifaIncCuentaContable,
    TipoInventarioTarifaIvaCuentaContable,
)
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc, DianTarifaIva
from ewoa.inventory.models.tipo_inventario import TipoDeInventario


@dataclass
class ResultadoPoblacion:
    creado: bool
    actualizado: bool
    tarifas_iva: int
    tarifas_inc: int = 0
    advertencias: list[str] = field(default_factory=list)


@dataclass
class ResultadoPoblacionTotal:
    resultados: list[ResultadoPoblacion] = field(default_factory=list)

    @property
    def advertencias(self) -> list[str]:
        return [
            aviso for resultado in self.resultados for aviso in resultado.advertencias
        ]

    @property
    def tarifas_iva(self) -> int:
        return sum(resultado.tarifas_iva for resultado in self.resultados)

    @property
    def tarifas_inc(self) -> int:
        return sum(resultado.tarifas_inc for resultado in self.resultados)

    @property
    def creado(self) -> bool:
        return any(resultado.creado for resultado in self.resultados)

    @property
    def actualizado(self) -> bool:
        return any(resultado.actualizado for resultado in self.resultados)


def _manager(model, using: str | None):
    return model.objects.using(using) if using else model.objects


def obtener_cuenta_puc(codigo: str, *, using: str | None) -> PlanDeCuentas | None:
    """
    Obtiene cuenta de detalle por código exacto o primer detalle bajo el prefijo.
    """
    qs = _manager(PlanDeCuentas, using).filter(activo=True)
    cuenta = qs.filter(cuenta_contable=codigo).first()
    if cuenta is not None and cuenta.es_tipo_detalle:
        return cuenta

    return (
        qs.filter(
            cuenta_contable__startswith=codigo,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        .order_by("cuenta_contable")
        .first()
    )


def _resolver_tarifa_iva(
    plantilla: TarifaIvaPlantilla,
    *,
    using: str | None,
) -> DianTarifaIva | None:
    qs = _manager(DianTarifaIva, using).filter(activo=True)
    if plantilla.exento:
        return qs.filter(exento=True).order_by("porcentaje", "pk").first()
    if plantilla.excluido:
        return qs.filter(excluido=True).order_by("porcentaje", "pk").first()
    if plantilla.porcentaje is not None:
        return (
            qs.filter(
                porcentaje=plantilla.porcentaje,
                exento=False,
                excluido=False,
            )
            .order_by("pk")
            .first()
        )
    return None


def resolver_tipo_inventario_para_plantilla(
    datos: dict,
    *,
    using: str | None,
) -> TipoDeInventario | None:
    """
    Resuelve tipo por descripción, luego por clasificación + concepto_compra.
    """
    manager = _manager(TipoDeInventario, using)
    descripcion = datos.get("descripcion")
    clasificacion = datos["tipo_inventario"]
    concepto = datos.get("concepto_compra")

    if descripcion:
        tipo = manager.filter(descripcion__iexact=descripcion).first()
        if tipo is not None:
            return tipo

    if concepto is not None:
        tipo = manager.filter(
            tipo_inventario=clasificacion,
            concepto_compra=concepto,
        ).first()
        if tipo is not None:
            return tipo
        return None

    candidatos = manager.filter(tipo_inventario=clasificacion, activo=True)
    if candidatos.count() == 1:
        return candidatos.first()
    return None


def asegurar_tipo_inventario(
    datos: dict,
    *,
    using: str | None,
) -> TipoDeInventario:
    manager = _manager(TipoDeInventario, using)
    tipo = resolver_tipo_inventario_para_plantilla(datos, using=using)

    if tipo is None:
        return manager.create(**datos, activo=True)

    cambios: list[str] = []
    for campo, valor in datos.items():
        if campo == "descripcion":
            continue
        if getattr(tipo, campo) != valor:
            setattr(tipo, campo, valor)
            cambios.append(campo)
    if not tipo.activo:
        tipo.activo = True
        cambios.append("activo")
    if cambios:
        tipo.save(update_fields=[*cambios, "updated_at"])
    return tipo


def parametrizacion_fc_existe(
    plantilla: PlantillaFacturaCompra,
    *,
    using: str | None = None,
) -> bool:
    tipo = resolver_tipo_inventario_para_plantilla(
        plantilla.tipo_inventario_datos,
        using=using,
    )
    if tipo is None or not tipo.activo:
        return False
    registro = (
        _manager(TipoInventarioCuentaContable, using)
        .filter(
            tipo_inventario=tipo,
            clase_documento=plantilla.clase_documento,
        )
        .first()
    )
    if registro is None or registro.cuenta_contable_proceso_id is None:
        return False
    tarifas_actuales = (
        _manager(TipoInventarioTarifaIvaCuentaContable, using)
        .filter(tipo_inventario_cuenta=registro)
        .count()
    )
    return tarifas_actuales >= len(plantilla.tarifas_iva)


def parametrizacion_mercancia_fc_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(MERCANCIA_FACTURA_COMPRA, using=using)


def parametrizacion_servicio_fc_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(SERVICIO_FACTURA_COMPRA, using=using)


def parametrizacion_materia_prima_fc_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(MATERIA_PRIMA_FACTURA_COMPRA, using=using)


def parametrizacion_mercancia_fv_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(MERCANCIA_FACTURA_VENTA, using=using)


def parametrizacion_servicio_fv_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(SERVICIO_FACTURA_VENTA, using=using)


def parametrizacion_honorarios_fc_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(HONORARIOS_FACTURA_COMPRA, using=using)


def parametrizacion_activo_fijo_fc_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(ACTIVO_FIJO_FACTURA_COMPRA, using=using)


def parametrizacion_activo_fijo_fv_existe(*, using: str | None = None) -> bool:
    return parametrizacion_fc_existe(ACTIVO_FIJO_FACTURA_VENTA, using=using)


def poblar_factura_compra(
    plantilla: PlantillaFacturaCompra,
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    """
    Crea o actualiza una parametrización FC según la plantilla indicada.
    """
    advertencias: list[str] = []

    if parametrizacion_fc_existe(plantilla, using=using) and not force:
        return ResultadoPoblacion(
            creado=False,
            actualizado=False,
            tarifas_iva=0,
            advertencias=[
                f"La parametrización {plantilla.etiqueta} ya existe. Use --force."
            ],
        )

    cuenta_proceso_padre = obtener_cuenta_puc(
        plantilla.cuenta_proceso_padre, using=using
    )
    if cuenta_proceso_padre is None:
        advertencias.append(
            f"[{plantilla.etiqueta}] No se encontró cuenta PUC "
            f"{plantilla.cuenta_proceso_padre}."
        )
        return ResultadoPoblacion(
            creado=False, actualizado=False, tarifas_iva=0, advertencias=advertencias
        )

    cuentas_opcionales: dict[str, PlanDeCuentas] = {}
    for campo, codigo in plantilla.cuentas_opcionales.items():
        cuenta = obtener_cuenta_puc(codigo, using=using)
        if cuenta is None:
            advertencias.append(
                f"[{plantilla.etiqueta}] No se encontró cuenta PUC {codigo} ({campo})."
            )
        else:
            cuentas_opcionales[campo] = cuenta

    tarifas_resueltas: list[dict] = []
    for item in plantilla.tarifas_iva:
        tarifa = _resolver_tarifa_iva(item, using=using)
        if tarifa is None:
            advertencias.append(
                f"[{plantilla.etiqueta}] No hay tarifa IVA activa para '{item.clave}'."
            )
            continue

        cuenta_proceso = obtener_cuenta_puc(item.cuenta_proceso, using=using)
        codigo_inventario = item.cuenta_inventario or item.cuenta_proceso
        codigo_costo = item.cuenta_costo or item.cuenta_proceso
        cuenta_inventario = obtener_cuenta_puc(codigo_inventario, using=using)
        cuenta_costo = obtener_cuenta_puc(codigo_costo, using=using)
        if not all((cuenta_proceso, cuenta_inventario, cuenta_costo)):
            advertencias.append(
                f"[{plantilla.etiqueta}] Cuentas incompletas para tarifa '{item.clave}'."
            )
            continue

        codigo_iva = item.cuenta_iva or item.cuenta_proceso
        cuenta_iva = obtener_cuenta_puc(codigo_iva, using=using)
        if cuenta_iva is None:
            advertencias.append(
                f"[{plantilla.etiqueta}] No se encontró cuenta IVA '{codigo_iva}' "
                f"para '{item.clave}'."
            )
            continue

        cuenta_devoluciones = cuentas_opcionales.get(
            "cuenta_contable_devoluciones_descuentos"
        )

        tarifas_resueltas.append(
            {
                "tarifa_iva": tarifa,
                "cuenta_contable_proceso": cuenta_proceso,
                "cuenta_contable_iva": cuenta_iva,
                "cuenta_contable_inventario": cuenta_inventario,
                "cuenta_contable_costo": cuenta_costo,
                "cuenta_contable_devoluciones": cuenta_devoluciones,
            }
        )

    if not tarifas_resueltas:
        advertencias.append(
            f"[{plantilla.etiqueta}] No se pudo armar ninguna fila de tarifa IVA. "
            "Verifique el PUC y las tarifas DIAN sincronizadas."
        )
        return ResultadoPoblacion(
            creado=False, actualizado=False, tarifas_iva=0, advertencias=advertencias
        )

    atomic_kwargs = {"using": using} if using else {}
    creado = False
    actualizado = False

    with transaction.atomic(**atomic_kwargs):
        tipo = asegurar_tipo_inventario(plantilla.tipo_inventario_datos, using=using)
        registro, was_created = _manager(
            TipoInventarioCuentaContable, using
        ).update_or_create(
            tipo_inventario=tipo,
            clase_documento=plantilla.clase_documento,
            defaults={
                "cuenta_contable_proceso": cuenta_proceso_padre,
                **cuentas_opcionales,
            },
        )
        creado = was_created
        actualizado = not was_created and force

        tarifa_ids = {item["tarifa_iva"].pk for item in tarifas_resueltas}
        _manager(TipoInventarioTarifaIvaCuentaContable, using).filter(
            tipo_inventario_cuenta=registro,
        ).exclude(tarifa_iva_id__in=tarifa_ids).delete()

        for item in tarifas_resueltas:
            _manager(TipoInventarioTarifaIvaCuentaContable, using).update_or_create(
                tipo_inventario_cuenta=registro,
                tarifa_iva=item["tarifa_iva"],
                defaults={
                    "cuenta_contable_iva": item["cuenta_contable_iva"],
                    "cuenta_contable_proceso": item["cuenta_contable_proceso"],
                    "cuenta_contable_inventario": item["cuenta_contable_inventario"],
                    "cuenta_contable_costo": item["cuenta_contable_costo"],
                    "cuenta_contable_devoluciones": item.get(
                        "cuenta_contable_devoluciones"
                    ),
                },
            )

        tarifas_inc = 0
        if plantilla.cuenta_inc:
            cuenta_inc = obtener_cuenta_puc(plantilla.cuenta_inc, using=using)
            if cuenta_inc is None:
                advertencias.append(
                    f"[{plantilla.etiqueta}] No se encontró cuenta PUC "
                    f"{plantilla.cuenta_inc} (INC)."
                )
            else:
                tarifas_inc_activas = list(
                    _manager(DianTarifaInc, using).filter(activo=True)
                )
                tarifa_inc_ids = {t.pk for t in tarifas_inc_activas}
                _manager(TipoInventarioTarifaIncCuentaContable, using).filter(
                    tipo_inventario_cuenta=registro,
                ).exclude(tarifa_inc_id__in=tarifa_inc_ids).delete()
                for tarifa_inc in tarifas_inc_activas:
                    _manager(
                        TipoInventarioTarifaIncCuentaContable, using
                    ).update_or_create(
                        tipo_inventario_cuenta=registro,
                        tarifa_inc=tarifa_inc,
                        defaults={"cuenta_contable": cuenta_inc},
                    )
                    tarifas_inc += 1

    return ResultadoPoblacion(
        creado=creado,
        actualizado=actualizado,
        tarifas_iva=len(tarifas_resueltas),
        tarifas_inc=tarifas_inc,
        advertencias=advertencias,
    )


def poblar_mercancia_factura_compra(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(MERCANCIA_FACTURA_COMPRA, using=using, force=force)


def poblar_servicio_factura_compra(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(SERVICIO_FACTURA_COMPRA, using=using, force=force)


def poblar_materia_prima_factura_compra(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(MATERIA_PRIMA_FACTURA_COMPRA, using=using, force=force)


def poblar_mercancia_factura_venta(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(MERCANCIA_FACTURA_VENTA, using=using, force=force)


def poblar_servicio_factura_venta(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(SERVICIO_FACTURA_VENTA, using=using, force=force)


def poblar_honorarios_factura_compra(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(HONORARIOS_FACTURA_COMPRA, using=using, force=force)


def poblar_activo_fijo_factura_compra(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(ACTIVO_FIJO_FACTURA_COMPRA, using=using, force=force)


def poblar_activo_fijo_factura_venta(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacion:
    return poblar_factura_compra(ACTIVO_FIJO_FACTURA_VENTA, using=using, force=force)


def poblar_tipo_inventario_cuenta_contable(
    *,
    using: str | None = None,
    force: bool = False,
) -> ResultadoPoblacionTotal:
    """
    Ejecuta todas las plantillas FC y FV definidas.
    """
    total = ResultadoPoblacionTotal()
    for plantilla in PLANTILLAS_TIPO_INVENTARIO_CUENTA_CONTABLE:
        total.resultados.append(
            poblar_factura_compra(plantilla, using=using, force=force)
        )
    return total
