"""
Catálogo esperado de reglas nómina × CC (UI y resumen).
"""

from __future__ import annotations

from dataclasses import dataclass

from django.utils.translation import gettext as _

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_NOM,
    BLOQUE_PAR,
    BLOQUE_PRV,
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
    CODIGOS_PARAFISCALES,
    CODIGOS_PROVISION,
    TIPO_REGLA_CONTRAPARTIDA,
    TIPO_REGLA_DEDUCCION,
    TIPO_REGLA_DEVENGO,
    TIPO_REGLA_GASTO,
    TIPO_REGLA_POR_PAGAR,
    TIPO_REGLA_PROVISION,
)
from ewoa.nomina.models.concepto import NominaConcepto


@dataclass(frozen=True)
class EsperadaReglaNomina:
    bloque: str
    codigo_concepto: str
    tipo_regla: str
    nombre: str
    nomina_concepto_id: int | None


def bloque_para_codigo(codigo: str, concepto: NominaConcepto | None) -> str | None:
    if codigo in CODIGOS_PARAFISCALES:
        return BLOQUE_PAR
    if codigo in CODIGOS_PROVISION:
        return BLOQUE_PRV
    if concepto is None:
        return None
    if concepto.tipo == NominaConcepto.Tipo.PROVISION:
        return BLOQUE_PRV
    if concepto.tipo in (
        NominaConcepto.Tipo.DEVENGO,
        NominaConcepto.Tipo.DEDUCCION,
        NominaConcepto.Tipo.APORTE,
    ):
        return BLOQUE_NOM
    return None


def tipos_regla_para_concepto(codigo: str, bloque: str) -> list[str]:
    if codigo == CODIGO_CONTRAPARTIDA_DIFERENCIA:
        return [TIPO_REGLA_CONTRAPARTIDA]
    if bloque == BLOQUE_PRV and codigo in CODIGOS_PROVISION:
        return [TIPO_REGLA_GASTO, TIPO_REGLA_PROVISION]
    if bloque == BLOQUE_PAR:
        return [TIPO_REGLA_GASTO, TIPO_REGLA_POR_PAGAR]
    if bloque == BLOQUE_NOM:
        concepto = NominaConcepto.objects.filter(codigo=codigo).first()
        if concepto and concepto.tipo == NominaConcepto.Tipo.DEDUCCION:
            return [TIPO_REGLA_DEDUCCION]
        return [TIPO_REGLA_DEVENGO]
    return [TIPO_REGLA_DEVENGO]


class NominaContabilidadCatalogoService:
    @classmethod
    def centros_costo_activos(cls):
        return CentroDeCosto.objects.filter(activo=True).order_by("descripcion")

    @classmethod
    def conceptos_contabilizables(cls):
        return NominaConcepto.objects.filter(activo=True).order_by("codigo")

    @classmethod
    def reglas_esperadas(cls) -> list[EsperadaReglaNomina]:
        esperadas: list[EsperadaReglaNomina] = []
        for concepto in cls.conceptos_contabilizables():
            bloque = bloque_para_codigo(concepto.codigo, concepto)
            if bloque is None:
                continue
            for tipo in tipos_regla_para_concepto(concepto.codigo, bloque):
                esperadas.append(
                    EsperadaReglaNomina(
                        bloque=bloque,
                        codigo_concepto=concepto.codigo,
                        tipo_regla=tipo,
                        nombre=concepto.nombre,
                        nomina_concepto_id=concepto.pk,
                    )
                )
        for bloque in (BLOQUE_NOM, BLOQUE_PRV, BLOQUE_PAR):
            esperadas.append(
                EsperadaReglaNomina(
                    bloque=bloque,
                    codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA,
                    tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
                    nombre=str(_("Contrapartida de la diferencia")),
                    nomina_concepto_id=None,
                )
            )
        return esperadas

    @classmethod
    def total_esperado_por_cc(cls) -> int:
        n_cc = cls.centros_costo_activos().count()
        if n_cc == 0:
            return 0
        return n_cc * len(cls.reglas_esperadas())
