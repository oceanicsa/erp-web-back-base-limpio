"""Utilidades compartidas — generación información exógena."""

from __future__ import annotations

from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Tuple

from django.db.models import Q, QuerySet

from ewoa.contabilidad.constants.dian_exogena_generar import (
    CODIGOS_TIPO_DOC_EXTERIOR,
    MODOS_CALCULO_ORDEN,
    NIT_EXTERIOR,
)
from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaConcepto,
    DianExogenaCuentaContable,
    DianExogenaFormato,
)
from ewoa.contabilidad.models.dian_exogena_tmp import (
    TmpDianExogenaNits,
    TmpDianExogenaNitsCuenta,
)
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
    DianExogenaColumnaDestinoService,
)


def conceptos_activos(formato: DianExogenaFormato) -> QuerySet[DianExogenaConcepto]:
    return (
        DianExogenaConcepto.objects.filter(formato=formato, activo=True)
        .select_related(
            "tercero_presentacion", "tercero_presentacion__tipo_identificacion"
        )
        .prefetch_related(
            "cuentas_contables__cuenta_contable",
            "cuentas_devolucion__cuenta_contable",
            "comprobantes_excluir",
        )
        .order_by("concepto")
    )


def conceptos_excluidos_cuantia(formato: DianExogenaFormato) -> set[int]:
    return set(
        DianExogenaConcepto.objects.filter(
            formato=formato,
            activo=True,
            aplica_cuantia_minima=False,
        ).values_list("concepto", flat=True)
    )


def construir_filtro_cuentas(
    cuentas_config: Iterable[DianExogenaCuentaContable],
) -> Optional[Q]:
    filtro = Q()
    for cc in cuentas_config:
        cuenta = cc.cuenta_contable
        if cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
            filtro |= Q(cuenta_contable_id=cuenta.id)
        else:
            filtro |= Q(
                cuenta_contable__cuenta_contable__startswith=cuenta.cuenta_contable
            )
    return filtro if filtro else None


def excluir_cuentas_devolucion(qs, devoluciones) -> QuerySet:
    for dev in devoluciones:
        cuenta = dev.cuenta_contable
        if cuenta.tipo_cuenta == TipoCuentaChoices.MAYOR:
            qs = qs.exclude(
                cuenta_contable__cuenta_contable__startswith=cuenta.cuenta_contable
            )
        else:
            qs = qs.exclude(cuenta_contable_id=cuenta.id)
    return qs


def filtro_cuentas_devolucion_incluir(devoluciones) -> Optional[Q]:
    """Condición LIKE para cuentas de devolución (formato 1007)."""
    filtro = Q()
    for dev in devoluciones:
        cuenta = dev.cuenta_contable
        if cuenta.tipo_cuenta == TipoCuentaChoices.MAYOR:
            filtro |= Q(
                cuenta_contable__cuenta_contable__startswith=cuenta.cuenta_contable
            )
        else:
            filtro |= Q(cuenta_contable_id=cuenta.id)
    return filtro if filtro else None


def resolver_nit(
    identificacion: str,
    codigo_tipo_doc: Optional[str],
    concepto: DianExogenaConcepto,
    *,
    verificar_presentacion: bool = True,
) -> str:
    """
    Resuelve el NIT a reportar por movimiento/saldo.

    ``tercero_presentacion`` solo cubre huecos sin identificación: no debe
    consolidar terceros distintos bajo el de presentación (Formato 1001).
    """
    nit = str(identificacion or "").strip()
    if codigo_tipo_doc in CODIGOS_TIPO_DOC_EXTERIOR:
        return NIT_EXTERIOR
    if not nit and verificar_presentacion and concepto.tercero_presentacion_id:
        return str(concepto.tercero_presentacion.identificacion).strip()
    return nit


def acumular_valores(
    registro: Dict[str, Decimal],
    *,
    es_debito: bool,
    total_valor: Decimal,
    total_base: Decimal,
    modo: str,
    restar_db_menos_cr: bool,
) -> None:
    sumar: Optional[bool] = None

    if modo == "I":
        sumar = (es_debito and restar_db_menos_cr) or (
            not es_debito and not restar_db_menos_cr
        )
    elif modo == "D":
        if not es_debito:
            return
        sumar = True
    elif modo == "C":
        if es_debito:
            return
        sumar = True
    elif modo == "DC":
        sumar = es_debito
    elif modo == "CD":
        sumar = not es_debito
    else:
        return

    signo = Decimal("1") if sumar else Decimal("-1")
    registro["valor"] += signo * total_valor
    registro["valor_base"] += signo * total_base


def acumular_devolucion(
    registro: Dict[str, Decimal],
    *,
    es_debito: bool,
    total_valor: Decimal,
    restar_db_menos_cr: bool,
) -> None:
    if (es_debito and restar_db_menos_cr) or (not es_debito and not restar_db_menos_cr):
        registro["valor_devolucion"] += total_valor
    else:
        registro["valor_devolucion"] -= total_valor


def acumular_interno_2276(
    registro: Dict[str, Decimal],
    *,
    es_debito: bool,
    naturaleza_cuenta: str,
    total_valor: Decimal,
    total_base: Decimal,
) -> None:
    if (es_debito and naturaleza_cuenta == "D") or (
        not es_debito and naturaleza_cuenta == "C"
    ):
        registro["valor"] += total_valor
        registro["valor_base"] += total_base
    else:
        registro["valor"] -= total_valor
        registro["valor_base"] -= total_base


def cuentas_modo_no_interno(concepto: DianExogenaConcepto) -> set[str]:
    return set(
        concepto.cuentas_contables.exclude(modo_calculo_valor="I")
        .select_related("cuenta_contable")
        .values_list("cuenta_contable__cuenta_contable", flat=True)
    )


def filtro_solo_empleados() -> Q:
    return Q(tercero__tipo_tercero__descripcion__icontains="empleado")


def queryset_movimientos_base(anio: int) -> QuerySet:
    return DocumentoCtItem.objects.filter(
        documento__anio=anio,
        documento__anulado=False,
        tercero__isnull=False,
    ).exclude(documento__mes=13)


def queryset_saldos_diciembre(anio: int) -> QuerySet:
    return SaldoContable.objects.filter(anio=anio, mes=12).select_related(
        "cuenta_contable",
        "tercero",
        "tercero__tipo_identificacion",
    )


def establecer_columnas_destino_cuentas(
    ejecucion_uuid,
    concepto: DianExogenaConcepto,
) -> None:
    codigo_formato = concepto.formato.formato
    primera = DianExogenaColumnaDestinoService.primera_columna(codigo_formato) or ""

    for cc in (
        concepto.cuentas_contables.exclude(columna_destino__isnull=True)
        .exclude(columna_destino="")
        .select_related("cuenta_contable")
    ):
        col = str(cc.columna_destino).strip().upper()
        cuenta_ref = cc.cuenta_contable.cuenta_contable
        if cc.cuenta_contable.tipo_cuenta == TipoCuentaChoices.MAYOR:
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid,
                concepto_dian=concepto.concepto,
                cuenta__startswith=cuenta_ref,
            ).update(columna_destino=col)
        else:
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid,
                concepto_dian=concepto.concepto,
                cuenta=cuenta_ref,
            ).update(columna_destino=col)

    if primera:
        TmpDianExogenaNitsCuenta.objects.filter(
            ejecucion_uuid=ejecucion_uuid,
            concepto_dian=concepto.concepto,
            columna_destino="",
        ).update(columna_destino=primera)


def establecer_columnas_destino_nits(
    ejecucion_uuid,
    concepto: DianExogenaConcepto,
) -> None:
    codigo_formato = concepto.formato.formato
    primera = DianExogenaColumnaDestinoService.primera_columna(codigo_formato) or ""

    for cc in (
        concepto.cuentas_contables.exclude(columna_destino__isnull=True)
        .exclude(columna_destino="")
        .select_related("cuenta_contable")
    ):
        col = str(cc.columna_destino).strip().upper()
        TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid,
            concepto_dian=concepto.concepto,
            columna_destino="",
        ).update(columna_destino=col)

    if primera:
        TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid,
            concepto_dian=concepto.concepto,
            columna_destino="",
        ).update(columna_destino=primera)
