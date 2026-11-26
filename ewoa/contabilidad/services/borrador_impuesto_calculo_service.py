"""
Motor de cálculo — borrador de impuestos (Fase 2 + ICA dinámico).

Aplica fórmulas parametrizadas sobre saldos del período. Soporta rangos PUC
(``4135..4175``) y actividades ICA con B5/C3 calculadas por fila.
"""

from __future__ import annotations

from decimal import Decimal

from django.utils import timezone

from ewoa.contabilidad.models.borrador_impuesto import (
    BorradorImpuestoCasilla,
    BorradorImpuestoDeclaracion,
    BorradorImpuestoDeclaracionValor,
    BorradorImpuestoIcaActividad,
    BorradorImpuestoParametrizacion,
)
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    ICA_CAMPOS_ACTIVIDAD,
    ICA_NUMEROS_CASILLA,
    TipoImpuestoBorradorChoices,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_evaluator import (
    evaluar_formula_parametrizacion,
)
from ewoa.contabilidad.services.borrador_impuesto_saldo_cuenta_service import (
    BorradorImpuestoSaldoCuentaService,
)


def _decimal_cero(valor: Decimal | None) -> Decimal:
    return valor if valor is not None else Decimal("0")


def _asegurar_actividad_inicial_ica(
    declaracion: BorradorImpuestoDeclaracion,
) -> BorradorImpuestoIcaActividad:
    """Crea «Actividad 1» si el borrador ICA no tiene filas."""
    existente = declaracion.ica_actividades.order_by("orden", "id").first()
    if existente:
        return existente
    return BorradorImpuestoIcaActividad.objects.create(
        declaracion=declaracion,
        orden=1,
        municipio="Por definir",
        descripcion="Actividad 1",
    )


class BorradorImpuestoCalculoService:
    """Ejecuta el motor de cálculo sobre una declaración en estado borrador."""

    @classmethod
    def calcular_declaracion(cls, declaracion: BorradorImpuestoDeclaracion) -> int:
        if declaracion.tipo_impuesto == TipoImpuestoBorradorChoices.ICA:
            actualizadas = cls._calcular_declaracion_ica(declaracion)
        else:
            actualizadas = cls._calcular_declaracion_estandar(declaracion)

        declaracion.calculado_en = timezone.now()
        declaracion.save(update_fields=["calculado_en", "updated_at"])
        return actualizadas

    @classmethod
    def _calcular_declaracion_estandar(
        cls,
        declaracion: BorradorImpuestoDeclaracion,
    ) -> int:
        casillas = list(
            BorradorImpuestoCasilla.objects.filter(
                tipo_impuesto=declaracion.tipo_impuesto,
            ).order_by("orden", "numero_casilla")
        )
        parametrizaciones = cls._mapa_parametrizaciones(declaracion.tipo_impuesto)
        saldos = BorradorImpuestoSaldoCuentaService.cargar_saldos_formulas(
            formulas=[
                p.formula
                for p in parametrizaciones.values()
                if p.formula and p.casilla.es_parametrizable
            ],
            anio=declaracion.anio,
            mes=declaracion.mes,
        )

        actualizadas = 0
        for casilla in casillas:
            valor_obj, _ = BorradorImpuestoDeclaracionValor.objects.get_or_create(
                declaracion=declaracion,
                casilla=casilla,
                ica_actividad=None,
            )
            if not casilla.es_parametrizable:
                continue

            param = parametrizaciones.get(casilla.id)
            if param is None or not param.formula:
                if not valor_obj.es_manual:
                    valor_obj.valor_calculado = None
                    valor_obj.save(update_fields=["valor_calculado", "updated_at"])
                continue

            resultado = evaluar_formula_parametrizacion(param.formula, saldos)
            if not valor_obj.es_manual:
                valor_obj.valor_calculado = resultado
                valor_obj.save(update_fields=["valor_calculado", "updated_at"])
                actualizadas += 1
        return actualizadas

    @classmethod
    def _calcular_declaracion_ica(cls, declaracion: BorradorImpuestoDeclaracion) -> int:
        _asegurar_actividad_inicial_ica(declaracion)
        casillas = {
            c.numero_casilla: c
            for c in BorradorImpuestoCasilla.objects.filter(
                tipo_impuesto=TipoImpuestoBorradorChoices.ICA,
                numero_casilla__in=ICA_NUMEROS_CASILLA,
            )
        }
        parametrizaciones = cls._mapa_parametrizaciones(TipoImpuestoBorradorChoices.ICA)
        saldos = BorradorImpuestoSaldoCuentaService.cargar_saldos_formulas(
            formulas=[p.formula for p in parametrizaciones.values() if p.formula],
            anio=declaracion.anio,
            mes=declaracion.mes,
        )

        actualizadas = 0
        actividades = list(declaracion.ica_actividades.order_by("orden", "id"))
        for actividad in actividades:
            valores_actividad: dict[str, BorradorImpuestoDeclaracionValor] = {}
            for numero in ICA_CAMPOS_ACTIVIDAD:
                casilla = casillas.get(numero)
                if casilla is None:
                    continue
                valor_obj, _ = BorradorImpuestoDeclaracionValor.objects.get_or_create(
                    declaracion=declaracion,
                    casilla=casilla,
                    ica_actividad=actividad,
                )
                valores_actividad[numero] = valor_obj
                param = parametrizaciones.get(casilla.id)
                if param and param.formula and not valor_obj.es_manual:
                    valor_obj.valor_calculado = evaluar_formula_parametrizacion(
                        param.formula,
                        saldos,
                    )
                    valor_obj.save(update_fields=["valor_calculado", "updated_at"])
                    actualizadas += 1
                elif not param or not param.formula:
                    if not valor_obj.es_manual:
                        valor_obj.valor_calculado = None
                        valor_obj.save(update_fields=["valor_calculado", "updated_at"])

            cls._calcular_derivados_ica_actividad(
                declaracion,
                actividad,
                valores_actividad,
                casillas,
            )
        return actualizadas

    @classmethod
    def _calcular_derivados_ica_actividad(
        cls,
        declaracion: BorradorImpuestoDeclaracion,
        actividad: BorradorImpuestoIcaActividad,
        valores_actividad: dict[str, BorradorImpuestoDeclaracionValor],
        casillas: dict[str, BorradorImpuestoCasilla],
    ) -> None:
        """B5 = B1−B2−B3−B4; C3 = B5×C1 para una actividad."""
        mapa = {
            num: _decimal_cero(v.valor_efectivo) for num, v in valores_actividad.items()
        }
        b5 = (
            mapa.get("B1", Decimal("0"))
            - mapa.get("B2", Decimal("0"))
            - mapa.get("B3", Decimal("0"))
            - mapa.get("B4", Decimal("0"))
        ).quantize(Decimal("0.01"))
        c3 = (b5 * mapa.get("C1", Decimal("0"))).quantize(Decimal("0.01"))

        for numero, calculado in (("B5", b5), ("C3", c3)):
            casilla = casillas.get(numero)
            if casilla is None:
                continue
            valor_obj, _ = BorradorImpuestoDeclaracionValor.objects.get_or_create(
                declaracion=declaracion,
                casilla=casilla,
                ica_actividad=actividad,
            )
            if valor_obj.es_manual:
                continue
            valor_obj.valor_calculado = calculado
            valor_obj.save(update_fields=["valor_calculado", "updated_at"])

    @classmethod
    def recalcular_derivados_ica_declaracion(
        cls,
        declaracion: BorradorImpuestoDeclaracion,
    ) -> None:
        """Recalcula B5/C3 de todas las actividades tras edición manual."""
        if declaracion.tipo_impuesto != TipoImpuestoBorradorChoices.ICA:
            return
        casillas = {
            c.numero_casilla: c
            for c in BorradorImpuestoCasilla.objects.filter(
                tipo_impuesto=TipoImpuestoBorradorChoices.ICA,
                numero_casilla__in=ICA_NUMEROS_CASILLA,
            )
        }
        for actividad in declaracion.ica_actividades.order_by("orden", "id"):
            valores = {
                v.casilla.numero_casilla: v
                for v in declaracion.valores.filter(
                    ica_actividad=actividad
                ).select_related("casilla")
            }
            cls._calcular_derivados_ica_actividad(
                declaracion,
                actividad,
                valores,
                casillas,
            )

    @staticmethod
    def _mapa_parametrizaciones(
        tipo_impuesto: int,
    ) -> dict[int, BorradorImpuestoParametrizacion]:
        return {
            p.casilla_id: p
            for p in BorradorImpuestoParametrizacion.objects.filter(
                casilla__tipo_impuesto=tipo_impuesto,
            ).select_related("casilla")
        }
