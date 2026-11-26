"""Procesadores por formato — generación información exógena."""

from __future__ import annotations

from decimal import Decimal
from typing import Dict, Tuple

from django.db.models import Q, Sum

from ewoa.contabilidad.constants.dian_exogena_generar import MODOS_CALCULO_ORDEN
from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaConcepto,
    DianExogenaFormato,
)
from ewoa.contabilidad.models.dian_exogena_tmp import (
    TmpDianExogenaFormato1647,
    TmpDianExogenaNits,
    TmpDianExogenaNitsCuenta,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
    DianExogenaColumnaDestinoService,
)
from ewoa.contabilidad.services.dian_exogena_generar_common import (
    acumular_devolucion,
    acumular_interno_2276,
    acumular_valores,
    conceptos_activos,
    construir_filtro_cuentas,
    cuentas_modo_no_interno,
    establecer_columnas_destino_cuentas,
    excluir_cuentas_devolucion,
    filtro_cuentas_devolucion_incluir,
    filtro_solo_empleados,
    queryset_movimientos_base,
    queryset_saldos_diciembre,
    resolver_nit,
)
from ewoa.contabilidad.services.dian_exogena_generar_cuantia import (
    DianExogenaCuantiaMinimaService,
)
from ewoa.contabilidad.services.dian_exogena_generar_tercero_info import (
    DianExogenaTerceroInfoService,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


def _columna_destino_cuenta(cc, codigo_formato: int) -> str:
    """Columna destino de la cuenta; vacío si el formato no usa catálogo de columnas."""
    if not DianExogenaColumnaDestinoService.formato_solicita_columna_destino(
        codigo_formato
    ):
        return ""
    return DianExogenaColumnaDestinoService.resolver_columna(
        codigo_formato, cc.columna_destino
    )


class DianExogenaGenerarProcesador:
    @classmethod
    def procesar(
        cls,
        *,
        codigo_formato: int,
        ejecucion_uuid,
        formato: DianExogenaFormato,
        anio: int,
        cuantia_minima_pesos: Decimal,
        solo_terceros_empleado: bool = False,
        cuenta_anticipo: str = "",
    ) -> None:
        if codigo_formato == 1001:
            cls._procesar_movimiento_cuenta(
                ejecucion_uuid, formato, anio, establecer_cols=True
            )
            cls._eliminar_ceros_cuentas(ejecucion_uuid, incluir_devolucion=False)
            DianExogenaCuantiaMinimaService.aplicar(
                codigo_formato, ejecucion_uuid, cuantia_minima_pesos, formato
            )
        elif codigo_formato in (1003, 2275):
            cls._procesar_movimiento_nit(ejecucion_uuid, formato, anio)
            cls._eliminar_ceros_nits(ejecucion_uuid)
            DianExogenaCuantiaMinimaService.aplicar(
                codigo_formato, ejecucion_uuid, cuantia_minima_pesos, formato
            )
        elif codigo_formato in (1004, 1005, 1006):
            cls._procesar_movimiento_nit_columna(ejecucion_uuid, formato, anio)
            cls._eliminar_ceros_nits(ejecucion_uuid)
            if codigo_formato != 1004:
                DianExogenaCuantiaMinimaService.aplicar(
                    codigo_formato, ejecucion_uuid, cuantia_minima_pesos, formato
                )
        elif codigo_formato == 1007:
            cls._procesar_movimiento_cuenta(
                ejecucion_uuid,
                formato,
                anio,
                establecer_cols=True,
                procesar_devoluciones=True,
            )
            cls._eliminar_ceros_cuentas(ejecucion_uuid, incluir_devolucion=True)
            DianExogenaCuantiaMinimaService.aplicar(
                codigo_formato, ejecucion_uuid, cuantia_minima_pesos, formato
            )
        elif codigo_formato in (1008, 1009):
            cls._procesar_saldos_nit(
                ejecucion_uuid, formato, anio, restar_db_menos_cr=True
            )
            cls._eliminar_ceros_nits(ejecucion_uuid)
            DianExogenaCuantiaMinimaService.aplicar(
                codigo_formato, ejecucion_uuid, cuantia_minima_pesos, formato
            )
        elif codigo_formato == 1010:
            cls._procesar_saldos_nit_columna(
                ejecucion_uuid, formato, anio, restar_db_menos_cr=True
            )
            cls._eliminar_ceros_nits(ejecucion_uuid)
            DianExogenaCuantiaMinimaService.aplicar(
                codigo_formato, ejecucion_uuid, cuantia_minima_pesos, formato
            )
        elif codigo_formato == 1011:
            cls._procesar_saldos_cuenta(
                ejecucion_uuid, formato, anio, restar_db_menos_cr=False
            )
            cls._eliminar_ceros_nits(ejecucion_uuid)
        elif codigo_formato == 1012:
            cls._procesar_saldos_nit(
                ejecucion_uuid, formato, anio, restar_db_menos_cr=True
            )
            cls._eliminar_ceros_nits(ejecucion_uuid)
            DianExogenaCuantiaMinimaService.aplicar(
                codigo_formato, ejecucion_uuid, cuantia_minima_pesos, formato
            )
        elif codigo_formato == 2276:
            cls._procesar_movimiento_cuenta_2276(
                ejecucion_uuid,
                formato,
                anio,
                cuantia_minima_pesos,
                solo_terceros_empleado=solo_terceros_empleado,
            )
        elif codigo_formato == 1647:
            cls._procesar_formato_1647(
                ejecucion_uuid,
                formato,
                anio,
                cuenta_anticipo=cuenta_anticipo,
            )

    @classmethod
    def _procesar_movimiento_cuenta(
        cls,
        ejecucion_uuid,
        formato: DianExogenaFormato,
        anio: int,
        *,
        establecer_cols: bool,
        procesar_devoluciones: bool = False,
    ) -> None:
        for concepto in conceptos_activos(formato):
            acumulado: Dict[Tuple[str, str], Dict[str, Decimal]] = {}
            excluir_tipos = list(
                concepto.comprobantes_excluir.values_list(
                    "tipo_comprobante_id", flat=True
                )
            )
            devoluciones = list(
                concepto.cuentas_devolucion.select_related("cuenta_contable")
            )

            for modo in MODOS_CALCULO_ORDEN:
                cuentas_modo = list(
                    concepto.cuentas_contables.filter(
                        modo_calculo_valor=modo
                    ).select_related("cuenta_contable")
                )
                filtro = construir_filtro_cuentas(cuentas_modo)
                if not filtro:
                    continue
                qs = queryset_movimientos_base(anio).filter(filtro)
                if excluir_tipos:
                    qs = qs.exclude(documento__tipo_comprobante_id__in=excluir_tipos)
                qs = excluir_cuentas_devolucion(qs, devoluciones)
                cls._acumular_movimientos_cuenta(
                    qs, concepto, modo, acumulado, restar_db_menos_cr=True
                )

            if acumulado:
                TmpDianExogenaNitsCuenta.objects.bulk_create(
                    [
                        TmpDianExogenaNitsCuenta(
                            ejecucion_uuid=ejecucion_uuid,
                            concepto_dian=concepto.concepto,
                            nit=nit,
                            cuenta=cuenta,
                            valor=vals["valor"],
                            valor_base=vals["valor_base"],
                            valor_devolucion=vals.get("valor_devolucion", Decimal("0")),
                        )
                        for (nit, cuenta), vals in acumulado.items()
                    ],
                    ignore_conflicts=True,
                )
                if establecer_cols:
                    establecer_columnas_destino_cuentas(ejecucion_uuid, concepto)

            if procesar_devoluciones and devoluciones:
                cls._procesar_devoluciones_cuenta(
                    ejecucion_uuid, concepto, anio, devoluciones
                )

    @classmethod
    def _procesar_devoluciones_cuenta(
        cls, ejecucion_uuid, concepto: DianExogenaConcepto, anio: int, devoluciones
    ) -> None:
        filtro = filtro_cuentas_devolucion_incluir(devoluciones)
        if not filtro:
            return
        qs = queryset_movimientos_base(anio).filter(filtro)
        agregados = qs.values(
            "tercero__identificacion",
            "tercero__tipo_identificacion__codigo_dian",
            "cuenta_contable__cuenta_contable",
            "debito_credito",
        ).annotate(total_valor=Sum("valor_movimiento"))

        for fila in agregados:
            nit = resolver_nit(
                fila["tercero__identificacion"],
                fila["tercero__tipo_identificacion__codigo_dian"],
                concepto,
                verificar_presentacion=False,
            )
            cuenta = fila["cuenta_contable__cuenta_contable"]
            reg, _ = TmpDianExogenaNitsCuenta.objects.get_or_create(
                ejecucion_uuid=ejecucion_uuid,
                concepto_dian=concepto.concepto,
                nit=nit,
                cuenta=cuenta,
                defaults={"valor": Decimal("0"), "valor_base": Decimal("0")},
            )
            vals = {"valor_devolucion": reg.valor_devolucion}
            acumular_devolucion(
                vals,
                es_debito=fila["debito_credito"] == "D",
                total_valor=Decimal(str(fila["total_valor"] or 0)),
                restar_db_menos_cr=True,
            )
            reg.valor_devolucion = vals["valor_devolucion"]
            reg.save(update_fields=["valor_devolucion"])

    @classmethod
    def _acumular_movimientos_cuenta(
        cls, qs, concepto, modo, acumulado, restar_db_menos_cr
    ):
        agregados = qs.values(
            "tercero__identificacion",
            "tercero__tipo_identificacion__codigo_dian",
            "cuenta_contable__cuenta_contable",
            "debito_credito",
        ).annotate(
            total_valor=Sum("valor_movimiento"),
            total_base=Sum("base_tarifa_origen"),
        )
        for fila in agregados:
            nit = resolver_nit(
                fila["tercero__identificacion"],
                fila["tercero__tipo_identificacion__codigo_dian"],
                concepto,
            )
            clave = (nit, fila["cuenta_contable__cuenta_contable"])
            reg = acumulado.setdefault(
                clave,
                {
                    "valor": Decimal("0"),
                    "valor_base": Decimal("0"),
                    "valor_devolucion": Decimal("0"),
                },
            )
            acumular_valores(
                reg,
                es_debito=fila["debito_credito"] == "D",
                total_valor=Decimal(str(fila["total_valor"] or 0)),
                total_base=Decimal(str(fila["total_base"] or 0)),
                modo=modo,
                restar_db_menos_cr=restar_db_menos_cr,
            )

    @classmethod
    def _procesar_movimiento_nit(
        cls, ejecucion_uuid, formato: DianExogenaFormato, anio: int
    ) -> None:
        codigo_formato = formato.formato
        for concepto in conceptos_activos(formato):
            acumulado: Dict[Tuple[str, str], Dict[str, Decimal]] = {}
            excluir_tipos = list(
                concepto.comprobantes_excluir.values_list(
                    "tipo_comprobante_id", flat=True
                )
            )
            devoluciones = list(
                concepto.cuentas_devolucion.select_related("cuenta_contable")
            )

            for cc in concepto.cuentas_contables.select_related("cuenta_contable"):
                col_dest = _columna_destino_cuenta(cc, codigo_formato)
                for modo in MODOS_CALCULO_ORDEN:
                    if cc.modo_calculo_valor != modo:
                        continue
                    filtro = construir_filtro_cuentas([cc])
                    if not filtro:
                        continue
                    qs = queryset_movimientos_base(anio).filter(filtro)
                    if excluir_tipos:
                        qs = qs.exclude(
                            documento__tipo_comprobante_id__in=excluir_tipos
                        )
                    qs = excluir_cuentas_devolucion(qs, devoluciones)
                    cls._acumular_movimientos_nit(
                        qs,
                        concepto,
                        modo,
                        acumulado,
                        restar_db_menos_cr=True,
                        columna_destino=col_dest,
                    )

            if acumulado:
                TmpDianExogenaNits.objects.bulk_create(
                    [
                        TmpDianExogenaNits(
                            ejecucion_uuid=ejecucion_uuid,
                            concepto_dian=concepto.concepto,
                            nit=nit,
                            columna_destino=col_dest,
                            valor=vals["valor"],
                            valor_base=vals["valor_base"],
                        )
                        for (nit, col_dest), vals in acumulado.items()
                    ],
                    ignore_conflicts=True,
                )

    @classmethod
    def _procesar_movimiento_nit_columna(
        cls, ejecucion_uuid, formato: DianExogenaFormato, anio: int
    ) -> None:
        codigo_formato = formato.formato
        for concepto in conceptos_activos(formato):
            acumulado: Dict[Tuple[str, str], Dict[str, Decimal]] = {}
            excluir_tipos = list(
                concepto.comprobantes_excluir.values_list(
                    "tipo_comprobante_id", flat=True
                )
            )
            devoluciones = list(
                concepto.cuentas_devolucion.select_related("cuenta_contable")
            )

            for cc in concepto.cuentas_contables.select_related("cuenta_contable"):
                col_dest = _columna_destino_cuenta(cc, codigo_formato)
                for modo in MODOS_CALCULO_ORDEN:
                    if cc.modo_calculo_valor != modo:
                        continue
                    filtro = construir_filtro_cuentas([cc])
                    if not filtro:
                        continue
                    qs = queryset_movimientos_base(anio).filter(filtro)
                    if excluir_tipos:
                        qs = qs.exclude(
                            documento__tipo_comprobante_id__in=excluir_tipos
                        )
                    qs = excluir_cuentas_devolucion(qs, devoluciones)
                    agregados = qs.values(
                        "tercero__identificacion",
                        "tercero__tipo_identificacion__codigo_dian",
                        "debito_credito",
                    ).annotate(
                        total_valor=Sum("valor_movimiento"),
                        total_base=Sum("base_tarifa_origen"),
                    )
                    for fila in agregados:
                        nit = resolver_nit(
                            fila["tercero__identificacion"],
                            fila["tercero__tipo_identificacion__codigo_dian"],
                            concepto,
                        )
                        clave = (nit, col_dest)
                        reg = acumulado.setdefault(
                            clave,
                            {"valor": Decimal("0"), "valor_base": Decimal("0")},
                        )
                        acumular_valores(
                            reg,
                            es_debito=fila["debito_credito"] == "D",
                            total_valor=Decimal(str(fila["total_valor"] or 0)),
                            total_base=Decimal(str(fila["total_base"] or 0)),
                            modo=modo,
                            restar_db_menos_cr=True,
                        )

            if acumulado:
                TmpDianExogenaNits.objects.bulk_create(
                    [
                        TmpDianExogenaNits(
                            ejecucion_uuid=ejecucion_uuid,
                            concepto_dian=concepto.concepto,
                            nit=nit,
                            columna_destino=col_dest,
                            valor=vals["valor"],
                            valor_base=vals["valor_base"],
                        )
                        for (nit, col_dest), vals in acumulado.items()
                    ],
                    ignore_conflicts=True,
                )

    @classmethod
    def _acumular_movimientos_nit(
        cls,
        qs,
        concepto,
        modo,
        acumulado,
        restar_db_menos_cr,
        *,
        columna_destino: str,
    ):
        agregados = qs.values(
            "tercero__identificacion",
            "tercero__tipo_identificacion__codigo_dian",
            "debito_credito",
        ).annotate(
            total_valor=Sum("valor_movimiento"),
            total_base=Sum("base_tarifa_origen"),
        )
        for fila in agregados:
            nit = resolver_nit(
                fila["tercero__identificacion"],
                fila["tercero__tipo_identificacion__codigo_dian"],
                concepto,
            )
            clave = (nit, columna_destino)
            reg = acumulado.setdefault(
                clave, {"valor": Decimal("0"), "valor_base": Decimal("0")}
            )
            acumular_valores(
                reg,
                es_debito=fila["debito_credito"] == "D",
                total_valor=Decimal(str(fila["total_valor"] or 0)),
                total_base=Decimal(str(fila["total_base"] or 0)),
                modo=modo,
                restar_db_menos_cr=restar_db_menos_cr,
            )

    @classmethod
    def _procesar_saldos_nit(
        cls,
        ejecucion_uuid,
        formato: DianExogenaFormato,
        anio: int,
        *,
        restar_db_menos_cr: bool,
    ) -> None:
        for concepto in conceptos_activos(formato):
            filtro = construir_filtro_cuentas(concepto.cuentas_contables.all())
            if not filtro:
                continue
            qs = queryset_saldos_diciembre(anio).filter(
                filtro,
                tercero__isnull=False,
                cuenta_contable__tipo_cuenta=TipoCuentaChoices.DETALLE,
            )
            acumulado: Dict[str, Decimal] = {}
            for saldo in qs.iterator():
                nit = resolver_nit(
                    saldo.tercero.identificacion,
                    getattr(saldo.tercero.tipo_identificacion, "codigo_dian", None),
                    concepto,
                )
                valor = saldo.saldo_final
                if not restar_db_menos_cr:
                    valor = -valor
                acumulado[nit] = acumulado.get(nit, Decimal("0")) + valor

            if acumulado:
                TmpDianExogenaNits.objects.bulk_create(
                    [
                        TmpDianExogenaNits(
                            ejecucion_uuid=ejecucion_uuid,
                            concepto_dian=concepto.concepto,
                            nit=nit,
                            valor=total,
                        )
                        for nit, total in acumulado.items()
                    ],
                    ignore_conflicts=True,
                )

    @classmethod
    def _procesar_saldos_nit_columna(
        cls,
        ejecucion_uuid,
        formato: DianExogenaFormato,
        anio: int,
        *,
        restar_db_menos_cr: bool,
    ) -> None:
        codigo_formato = formato.formato
        for concepto in conceptos_activos(formato):
            acumulado: Dict[Tuple[str, str], Decimal] = {}
            for cc in concepto.cuentas_contables.select_related("cuenta_contable"):
                col_dest = _columna_destino_cuenta(cc, codigo_formato)
                filtro = construir_filtro_cuentas([cc])
                if not filtro:
                    continue
                qs = queryset_saldos_diciembre(anio).filter(
                    filtro,
                    tercero__isnull=False,
                    cuenta_contable__tipo_cuenta=TipoCuentaChoices.DETALLE,
                )
                for saldo in qs.iterator():
                    nit = resolver_nit(
                        saldo.tercero.identificacion,
                        getattr(saldo.tercero.tipo_identificacion, "codigo_dian", None),
                        concepto,
                    )
                    valor = saldo.saldo_final
                    if not restar_db_menos_cr:
                        valor = -valor
                    clave = (nit, col_dest)
                    acumulado[clave] = acumulado.get(clave, Decimal("0")) + valor

            if acumulado:
                TmpDianExogenaNits.objects.bulk_create(
                    [
                        TmpDianExogenaNits(
                            ejecucion_uuid=ejecucion_uuid,
                            concepto_dian=concepto.concepto,
                            nit=nit,
                            columna_destino=col_dest,
                            valor=total,
                        )
                        for (nit, col_dest), total in acumulado.items()
                    ],
                    ignore_conflicts=True,
                )

    @classmethod
    def _procesar_saldos_cuenta(
        cls,
        ejecucion_uuid,
        formato: DianExogenaFormato,
        anio: int,
        *,
        restar_db_menos_cr: bool,
    ) -> None:
        for concepto in conceptos_activos(formato):
            filtro = construir_filtro_cuentas(concepto.cuentas_contables.all())
            if not filtro:
                continue
            total = Decimal("0")
            for saldo in queryset_saldos_diciembre(anio).filter(filtro).iterator():
                valor = saldo.saldo_final
                if not restar_db_menos_cr:
                    valor = -valor
                total += valor
            if total == 0:
                continue
            nit = "0"
            if concepto.tercero_presentacion_id:
                nit = str(concepto.tercero_presentacion.identificacion).strip()
            TmpDianExogenaNits.objects.create(
                ejecucion_uuid=ejecucion_uuid,
                concepto_dian=concepto.concepto,
                nit=nit,
                valor=total,
            )

    @classmethod
    def _procesar_movimiento_cuenta_2276(
        cls,
        ejecucion_uuid,
        formato: DianExogenaFormato,
        anio: int,
        cuantia_minima_pesos: Decimal,
        *,
        solo_terceros_empleado: bool,
    ) -> None:
        naturaleza_por_cuenta: Dict[str, str] = dict(
            PlanDeCuentas.objects.values_list("cuenta_contable", "naturaleza")
        )

        for concepto in conceptos_activos(formato):
            acumulado: Dict[Tuple[str, str], Dict[str, Decimal]] = {}
            excluir_tipos = list(
                concepto.comprobantes_excluir.values_list(
                    "tipo_comprobante_id", flat=True
                )
            )
            devoluciones = list(
                concepto.cuentas_devolucion.select_related("cuenta_contable")
            )

            for modo in MODOS_CALCULO_ORDEN:
                cuentas_modo = list(
                    concepto.cuentas_contables.filter(
                        modo_calculo_valor=modo
                    ).select_related("cuenta_contable")
                )
                filtro = construir_filtro_cuentas(cuentas_modo)
                if not filtro:
                    continue
                qs = queryset_movimientos_base(anio).filter(filtro)
                if excluir_tipos:
                    qs = qs.exclude(documento__tipo_comprobante_id__in=excluir_tipos)
                qs = excluir_cuentas_devolucion(qs, devoluciones)
                if solo_terceros_empleado:
                    qs = qs.filter(filtro_solo_empleados())

                agregados = qs.values(
                    "tercero__identificacion",
                    "tercero__tipo_identificacion__codigo_dian",
                    "cuenta_contable__cuenta_contable",
                    "debito_credito",
                ).annotate(
                    total_valor=Sum("valor_movimiento"),
                    total_base=Sum("base_tarifa_origen"),
                )

                for fila in agregados:
                    cuenta = fila["cuenta_contable__cuenta_contable"]
                    es_debito = fila["debito_credito"] == "D"
                    naturaleza = naturaleza_por_cuenta.get(cuenta, "D")

                    if modo == "I" and es_debito != (naturaleza == "D"):
                        continue

                    nit = resolver_nit(
                        fila["tercero__identificacion"],
                        fila["tercero__tipo_identificacion__codigo_dian"],
                        concepto,
                    )
                    clave = (nit, cuenta)
                    reg = acumulado.setdefault(
                        clave,
                        {
                            "valor": Decimal("0"),
                            "valor_base": Decimal("0"),
                            "valor_devolucion": Decimal("0"),
                        },
                    )
                    total_valor = Decimal(str(fila["total_valor"] or 0))
                    total_base = Decimal(str(fila["total_base"] or 0))
                    if modo == "I":
                        acumular_interno_2276(
                            reg,
                            es_debito=es_debito,
                            naturaleza_cuenta=naturaleza,
                            total_valor=total_valor,
                            total_base=total_base,
                        )
                    else:
                        acumular_valores(
                            reg,
                            es_debito=es_debito,
                            total_valor=total_valor,
                            total_base=total_base,
                            modo=modo,
                            restar_db_menos_cr=False,
                        )

            if acumulado:
                TmpDianExogenaNitsCuenta.objects.bulk_create(
                    [
                        TmpDianExogenaNitsCuenta(
                            ejecucion_uuid=ejecucion_uuid,
                            concepto_dian=concepto.concepto,
                            nit=nit,
                            cuenta=cuenta,
                            valor=vals["valor"],
                            valor_base=vals["valor_base"],
                        )
                        for (nit, cuenta), vals in acumulado.items()
                    ],
                    ignore_conflicts=True,
                )
                establecer_columnas_destino_cuentas(ejecucion_uuid, concepto)

        DianExogenaCuantiaMinimaService.aplicar(
            codigo_formato=2276,
            ejecucion_uuid=ejecucion_uuid,
            cuantia_minima=cuantia_minima_pesos,
            formato=formato,
        )
        for concepto in conceptos_activos(formato):
            establecer_columnas_destino_cuentas(ejecucion_uuid, concepto)
            cls._eliminar_negativos_2276(ejecucion_uuid, concepto)
        cls._eliminar_ceros_cuentas(ejecucion_uuid, incluir_devolucion=False)

    @classmethod
    def _eliminar_negativos_2276(
        cls, ejecucion_uuid, concepto: DianExogenaConcepto
    ) -> None:
        cuentas_no_interno = cuentas_modo_no_interno(concepto)
        qs = TmpDianExogenaNitsCuenta.objects.filter(
            ejecucion_uuid=ejecucion_uuid,
            concepto_dian=concepto.concepto,
            valor__lt=0,
        )
        if cuentas_no_interno:
            qs = qs.exclude(cuenta__in=cuentas_no_interno)
        qs.update(valor=Decimal("0"))

        qs_base = TmpDianExogenaNitsCuenta.objects.filter(
            ejecucion_uuid=ejecucion_uuid,
            concepto_dian=concepto.concepto,
            valor_base__lt=0,
        )
        if cuentas_no_interno:
            qs_base = qs_base.exclude(cuenta__in=cuentas_no_interno)
        qs_base.update(valor_base=Decimal("0"))

    @classmethod
    def _procesar_formato_1647(
        cls,
        ejecucion_uuid,
        formato: DianExogenaFormato,
        anio: int,
        *,
        cuenta_anticipo: str,
    ) -> None:
        prefijo = cuenta_anticipo.strip()
        if not prefijo:
            return

        documentos_ct = list(
            DocumentoCt.objects.filter(
                anio=anio,
                anulado=False,
                documento_inv_origen__isnull=False,
                documento_inv_origen__anulado=False,
                documento_inv_origen__tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                ),
            ).select_related(
                "documento_inv_origen__tercero__tipo_identificacion",
                "documento_inv_origen__tercero__ciudad__region__pais",
            )
        )

        for concepto in conceptos_activos(formato):
            registros: Dict[Tuple[str, str], TmpDianExogenaFormato1647] = {}

            for doc_ct in documentos_ct:
                inv = doc_ct.documento_inv_origen
                origen = inv.tercero
                if origen is None:
                    continue

                items = DocumentoCtItem.objects.filter(
                    documento=doc_ct,
                    debito_credito="C",
                    cuenta_contable__cuenta_contable__startswith=prefijo,
                    tercero__isnull=False,
                ).select_related(
                    "tercero__tipo_identificacion",
                    "tercero__ciudad__region__pais",
                )
                if not items.exists():
                    continue

                datos_origen = DianExogenaTerceroInfoService.datos_tercero_1647(origen)
                valor_operacion = Decimal(str(inv.tot_gran_total or 0))
                claves_operacion_aplicada: set[Tuple[str, str]] = set()

                for item in items:
                    destino = item.tercero
                    clave = (
                        str(origen.identificacion).strip(),
                        str(destino.identificacion).strip(),
                    )
                    reg = registros.get(clave)
                    if reg is None:
                        datos_dest = DianExogenaTerceroInfoService.datos_tercero_1647(
                            destino
                        )
                        reg = TmpDianExogenaFormato1647(
                            ejecucion_uuid=ejecucion_uuid,
                            concepto_dian=concepto.concepto,
                            tercero_origen_nit=clave[0],
                            tercero_origen_dv=datos_origen["dv"],
                            tercero_origen_tipo_ident=datos_origen["tipo_ident"],
                            tercero_origen_apellido1=datos_origen["apellido1"],
                            tercero_origen_apellido2=datos_origen["apellido2"],
                            tercero_origen_nombre1=datos_origen["nombre1"],
                            tercero_origen_nombre2=datos_origen["nombre2"],
                            tercero_origen_razon_social=datos_origen["razon_social"],
                            tercero_origen_pais=datos_origen["pais"],
                            tercero_destino_nit=clave[1],
                            tercero_destino_tipo_ident=datos_dest["tipo_ident"],
                            tercero_destino_apellido1=datos_dest["apellido1"],
                            tercero_destino_apellido2=datos_dest["apellido2"],
                            tercero_destino_nombre1=datos_dest["nombre1"],
                            tercero_destino_nombre2=datos_dest["nombre2"],
                            tercero_destino_razon_social=datos_dest["razon_social"],
                            tercero_destino_direccion=datos_dest["direccion"],
                            tercero_destino_departamento=datos_dest["departamento"],
                            tercero_destino_municipio=datos_dest["municipio"],
                            tercero_destino_pais=datos_dest["pais"],
                        )
                        registros[clave] = reg

                    if clave not in claves_operacion_aplicada:
                        reg.valor_operacion += valor_operacion
                        claves_operacion_aplicada.add(clave)
                    reg.valor_reintegro += Decimal(str(item.valor_movimiento or 0))

            if registros:
                TmpDianExogenaFormato1647.objects.bulk_create(
                    list(registros.values()),
                    ignore_conflicts=True,
                )

    @staticmethod
    def _eliminar_ceros_cuentas(ejecucion_uuid, *, incluir_devolucion: bool) -> None:
        if incluir_devolucion:
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid, valor=0, valor_devolucion=0
            ).delete()
        else:
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid, valor=0
            ).delete()

    @staticmethod
    def _eliminar_ceros_nits(ejecucion_uuid) -> None:
        TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid, valor=0
        ).delete()
