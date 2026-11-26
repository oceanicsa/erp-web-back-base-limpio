"""Cuantía mínima — generación información exógena."""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Max, Q, Sum

from ewoa.contabilidad.constants.dian_exogena_generar import NIT_MENOR_CUANTIA
from ewoa.contabilidad.models.dian_exogena import DianExogenaFormato
from ewoa.contabilidad.models.dian_exogena_tmp import (
    TmpDianExogenaNits,
    TmpDianExogenaNitsCuenta,
)
from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
    DianExogenaColumnaDestinoService,
)
from ewoa.contabilidad.services.dian_exogena_generar_common import (
    conceptos_excluidos_cuantia,
)


def _primera_columna(formato: DianExogenaFormato) -> str:
    return DianExogenaColumnaDestinoService.primera_columna(formato.formato) or ""


def _q_columna_principal(formato: DianExogenaFormato) -> Q:
    primera = _primera_columna(formato)
    return Q(columna_destino="") | Q(columna_destino=primera)


def _q_columna_secundaria(formato: DianExogenaFormato) -> Q:
    primera = _primera_columna(formato)
    return ~Q(columna_destino="") & ~Q(columna_destino=primera)


class DianExogenaCuantiaMinimaService:
    @classmethod
    def aplicar(
        cls,
        codigo_formato: int,
        ejecucion_uuid,
        cuantia_minima: Decimal,
        formato: DianExogenaFormato,
    ) -> None:
        if cuantia_minima <= 0:
            return
        if codigo_formato == 1001:
            cls._aplicar_1001(ejecucion_uuid, cuantia_minima, formato)
        elif codigo_formato in (1003, 2275):
            cls._aplicar_por_concepto_nit(ejecucion_uuid, cuantia_minima, formato)
        elif codigo_formato in (1005, 1010):
            cls._aplicar_por_nit(ejecucion_uuid, cuantia_minima, formato)
        elif codigo_formato == 1006:
            cls._aplicar_por_nit_todas_columnas(ejecucion_uuid, cuantia_minima, formato)
        elif codigo_formato == 1007:
            cls._aplicar_1007(ejecucion_uuid, cuantia_minima, formato)
        elif codigo_formato in (1008, 1009, 1012):
            cls._aplicar_sin_columna_destino(ejecucion_uuid, cuantia_minima, formato)
        elif codigo_formato == 2276:
            cls._aplicar_2276(ejecucion_uuid, cuantia_minima, formato)

    @classmethod
    def _aplicar_1001(
        cls, ejecucion_uuid, cuantia_minima: Decimal, formato: DianExogenaFormato
    ) -> None:
        primera = _primera_columna(formato)
        excluidos = conceptos_excluidos_cuantia(formato)
        conceptos = (
            TmpDianExogenaNitsCuenta.objects.filter(ejecucion_uuid=ejecucion_uuid)
            .values_list("concepto_dian", flat=True)
            .distinct()
        )
        for concepto_dian in conceptos:
            if concepto_dian in excluidos:
                continue
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
            ).update(bandera=0)

            # Umbral sobre el total del NIT en todas las columnas (M, N, …).
            # Antes, montos solo en columnas secundarias (p. ej. N) se marcaban
            # siempre como “superan” y la cuantía no se aplicaba.
            agregados = (
                TmpDianExogenaNitsCuenta.objects.filter(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                )
                .values("nit")
                .annotate(total=Sum("valor"))
            )
            nits_superan = [
                r["nit"]
                for r in agregados
                if abs(Decimal(str(r["total"] or 0))) >= cuantia_minima
            ]
            if nits_superan:
                TmpDianExogenaNitsCuenta.objects.filter(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                    nit__in=nits_superan,
                ).update(bandera=1)

            menores = (
                TmpDianExogenaNitsCuenta.objects.filter(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                    bandera=0,
                )
                .values("cuenta")
                .annotate(
                    total_valor=Sum("valor"),
                    total_base=Sum("valor_base"),
                    total_dev=Sum("valor_devolucion"),
                    col_destino=Max("columna_destino"),
                )
            )
            for grupo in menores:
                TmpDianExogenaNitsCuenta.objects.update_or_create(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                    nit=NIT_MENOR_CUANTIA,
                    cuenta=grupo["cuenta"],
                    defaults={
                        "columna_destino": grupo["col_destino"] or primera,
                        "valor": grupo["total_valor"] or Decimal("0"),
                        "valor_base": grupo["total_base"] or Decimal("0"),
                        "valor_devolucion": grupo["total_dev"] or Decimal("0"),
                    },
                )
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid,
                concepto_dian=concepto_dian,
                bandera=0,
            ).exclude(nit=NIT_MENOR_CUANTIA).delete()

    @classmethod
    def _aplicar_por_concepto_nit(
        cls, ejecucion_uuid, cuantia_minima: Decimal, formato: DianExogenaFormato
    ) -> None:
        primera = _primera_columna(formato)
        excluidos = conceptos_excluidos_cuantia(formato)
        conceptos = (
            TmpDianExogenaNits.objects.filter(ejecucion_uuid=ejecucion_uuid)
            .values_list("concepto_dian", flat=True)
            .distinct()
        )
        for concepto_dian in conceptos:
            if concepto_dian in excluidos:
                continue
            agregados = (
                TmpDianExogenaNits.objects.filter(
                    ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
                )
                .values("nit")
                .annotate(total=Sum("valor"))
            )
            nits_superan = {
                r["nit"]
                for r in agregados
                if abs(Decimal(str(r["total"] or 0))) >= cuantia_minima
            }
            menores = (
                TmpDianExogenaNits.objects.filter(
                    ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
                )
                .exclude(nit__in=nits_superan)
                .aggregate(
                    total_valor=Sum("valor"),
                    total_base=Sum("valor_base"),
                )
            )
            if menores["total_valor"]:
                TmpDianExogenaNits.objects.update_or_create(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                    nit=NIT_MENOR_CUANTIA,
                    columna_destino=primera,
                    defaults={
                        "valor": menores["total_valor"] or Decimal("0"),
                        "valor_base": menores["total_base"] or Decimal("0"),
                    },
                )
            TmpDianExogenaNits.objects.filter(
                ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
            ).exclude(nit__in=nits_superan).exclude(nit=NIT_MENOR_CUANTIA).delete()

    @classmethod
    def _aplicar_por_nit(
        cls, ejecucion_uuid, cuantia_minima: Decimal, formato: DianExogenaFormato
    ) -> None:
        primera = _primera_columna(formato)
        agregados = (
            TmpDianExogenaNits.objects.filter(
                ejecucion_uuid=ejecucion_uuid,
            )
            .filter(_q_columna_principal(formato))
            .values("nit")
            .annotate(total=Sum("valor"))
        )
        nits_superan = {
            r["nit"]
            for r in agregados
            if abs(Decimal(str(r["total"] or 0))) >= cuantia_minima
        }
        nits_otras = set(
            TmpDianExogenaNits.objects.filter(
                ejecucion_uuid=ejecucion_uuid,
            )
            .filter(_q_columna_secundaria(formato))
            .values_list("nit", flat=True)
        )
        excluir = nits_superan | nits_otras
        menores = (
            TmpDianExogenaNits.objects.filter(
                ejecucion_uuid=ejecucion_uuid,
            )
            .filter(_q_columna_principal(formato))
            .exclude(nit__in=excluir)
            .aggregate(
                total_valor=Sum("valor"),
                total_base=Sum("valor_base"),
            )
        )
        if menores["total_valor"]:
            TmpDianExogenaNits.objects.update_or_create(
                ejecucion_uuid=ejecucion_uuid,
                concepto_dian=0,
                nit=NIT_MENOR_CUANTIA,
                columna_destino=primera,
                defaults={
                    "valor": menores["total_valor"] or Decimal("0"),
                    "valor_base": menores["total_base"] or Decimal("0"),
                },
            )
        TmpDianExogenaNits.objects.filter(
            ejecucion_uuid=ejecucion_uuid,
        ).filter(
            _q_columna_principal(formato)
        ).exclude(nit__in=excluir).exclude(nit=NIT_MENOR_CUANTIA).delete()

    @classmethod
    def _aplicar_por_nit_todas_columnas(
        cls, ejecucion_uuid, cuantia_minima: Decimal, formato: DianExogenaFormato
    ) -> None:
        primera = _primera_columna(formato)
        excluidos = conceptos_excluidos_cuantia(formato)
        conceptos = (
            TmpDianExogenaNits.objects.filter(ejecucion_uuid=ejecucion_uuid)
            .values_list("concepto_dian", flat=True)
            .distinct()
        )
        for concepto_dian in conceptos:
            if concepto_dian in excluidos:
                continue
            agregados = (
                TmpDianExogenaNits.objects.filter(
                    ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
                )
                .values("nit", "columna_destino")
                .annotate(total=Sum("valor"))
            )
            nits_superan = {
                r["nit"]
                for r in agregados
                if abs(Decimal(str(r["total"] or 0))) >= cuantia_minima
            }
            menores = (
                TmpDianExogenaNits.objects.filter(
                    ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
                )
                .exclude(nit__in=nits_superan)
                .values("columna_destino")
                .annotate(
                    total_valor=Sum("valor"),
                    total_base=Sum("valor_base"),
                    total_dev=Sum("valor_devolucion"),
                )
            )
            for grupo in menores:
                TmpDianExogenaNits.objects.update_or_create(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                    nit=NIT_MENOR_CUANTIA,
                    columna_destino=grupo["columna_destino"] or primera,
                    defaults={
                        "valor": grupo["total_valor"] or Decimal("0"),
                        "valor_base": grupo["total_base"] or Decimal("0"),
                        "valor_devolucion": grupo["total_dev"] or Decimal("0"),
                    },
                )
            TmpDianExogenaNits.objects.filter(
                ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
            ).exclude(nit__in=nits_superan).exclude(nit=NIT_MENOR_CUANTIA).delete()

    @classmethod
    def _aplicar_1007(
        cls, ejecucion_uuid, cuantia_minima: Decimal, formato: DianExogenaFormato
    ) -> None:
        primera = _primera_columna(formato)
        excluidos = conceptos_excluidos_cuantia(formato)
        conceptos = (
            TmpDianExogenaNitsCuenta.objects.filter(ejecucion_uuid=ejecucion_uuid)
            .values_list("concepto_dian", flat=True)
            .distinct()
        )
        for concepto_dian in conceptos:
            if concepto_dian in excluidos:
                continue
            agregados = (
                TmpDianExogenaNitsCuenta.objects.filter(
                    ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
                )
                .values("nit")
                .annotate(
                    total_valor=Sum("valor"),
                    total_dev=Sum("valor_devolucion"),
                )
            )
            nits_superan = {
                r["nit"]
                for r in agregados
                if abs(Decimal(str(r["total_valor"] or 0))) >= cuantia_minima
                or abs(Decimal(str(r["total_dev"] or 0))) >= cuantia_minima
            }
            menores = (
                TmpDianExogenaNitsCuenta.objects.filter(
                    ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
                )
                .exclude(nit__in=nits_superan)
                .aggregate(
                    total_valor=Sum("valor"),
                    total_base=Sum("valor_base"),
                    total_dev=Sum("valor_devolucion"),
                )
            )
            if menores["total_valor"] or menores["total_dev"]:
                TmpDianExogenaNitsCuenta.objects.update_or_create(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                    nit=NIT_MENOR_CUANTIA,
                    cuenta="",
                    defaults={
                        "columna_destino": primera,
                        "valor": menores["total_valor"] or Decimal("0"),
                        "valor_base": menores["total_base"] or Decimal("0"),
                        "valor_devolucion": menores["total_dev"] or Decimal("0"),
                    },
                )
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid, concepto_dian=concepto_dian
            ).exclude(nit__in=nits_superan).exclude(nit=NIT_MENOR_CUANTIA).delete()

    @classmethod
    def _aplicar_2276(
        cls, ejecucion_uuid, cuantia_minima: Decimal, formato: DianExogenaFormato
    ) -> None:
        primera = _primera_columna(formato)
        excluidos = conceptos_excluidos_cuantia(formato)
        conceptos = (
            TmpDianExogenaNitsCuenta.objects.filter(ejecucion_uuid=ejecucion_uuid)
            .values_list("concepto_dian", flat=True)
            .distinct()
        )
        for concepto_dian in conceptos:
            if concepto_dian in excluidos:
                continue
            agregados = (
                TmpDianExogenaNitsCuenta.objects.filter(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                )
                .values("nit")
                .annotate(total=Sum("valor"))
            )
            nits_superan = {
                r["nit"]
                for r in agregados
                if abs(Decimal(str(r["total"] or 0))) >= cuantia_minima
            }
            menores = (
                TmpDianExogenaNitsCuenta.objects.filter(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                )
                .exclude(valor=0)
                .exclude(nit__in=nits_superan)
                .values("cuenta")
                .annotate(
                    total_valor=Sum("valor"),
                    total_base=Sum("valor_base"),
                )
            )
            for grupo in menores:
                TmpDianExogenaNitsCuenta.objects.update_or_create(
                    ejecucion_uuid=ejecucion_uuid,
                    concepto_dian=concepto_dian,
                    nit=NIT_MENOR_CUANTIA,
                    cuenta=grupo["cuenta"],
                    defaults={
                        "columna_destino": primera,
                        "valor": grupo["total_valor"] or Decimal("0"),
                        "valor_base": grupo["total_base"] or Decimal("0"),
                    },
                )
            TmpDianExogenaNitsCuenta.objects.filter(
                ejecucion_uuid=ejecucion_uuid,
                concepto_dian=concepto_dian,
            ).exclude(valor=0).exclude(nit__in=nits_superan).exclude(
                nit=NIT_MENOR_CUANTIA
            ).delete()

    @classmethod
    def _aplicar_sin_columna_destino(
        cls, ejecucion_uuid, cuantia_minima: Decimal, formato: DianExogenaFormato
    ) -> None:
        cls._aplicar_por_concepto_nit(ejecucion_uuid, cuantia_minima, formato)
