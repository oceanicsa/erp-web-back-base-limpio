"""
Servicios — parametrización borrador de impuestos (Fase 1, HU-BI-001).

Orquesta listado de tipos/casillas y persistencia de fórmulas por casilla.
No calcula valores del borrador (eso corresponde a Fase 2).

Permiso requerido en todas las operaciones:
    - ``is_staff`` o ``is_superuser``, o
    - ``contabilidad.borradorimpuestoparametrizacion_configure``.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoCasillaNoEncontradaError,
    BorradorImpuestoCasillaNoParametrizableError,
    BorradorImpuestoDatoRequeridoError,
    BorradorImpuestoDatosInvalidosError,
    BorradorImpuestoFormulaInvalidaError,
)
from ewoa.contabilidad.models.borrador_impuesto import (
    BorradorImpuestoCasilla,
    BorradorImpuestoParametrizacion,
)
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    FORMULARIO_DIAN_POR_TIPO,
    TipoImpuestoBorradorChoices,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_validator import (
    validar_formula_parametrizacion,
)
from ewoa.contabilidad.services.borrador_impuesto_permissions import (
    validar_permiso_configurar,
)


def _parse_tipo_impuesto(valor: Any) -> int:
    """
    Convierte y valida el tipo de impuesto contra :class:`TipoImpuestoBorradorChoices`.

    Raises:
        BorradorImpuestoDatosInvalidosError: Valor no numérico o fuera de rango (BIMP_003).
    """
    try:
        tipo = int(valor)
    except (TypeError, ValueError) as exc:
        raise BorradorImpuestoDatosInvalidosError(
            "El tipo de impuesto no es válido.",
            field="tipo_impuesto",
        ) from exc
    if tipo not in TipoImpuestoBorradorChoices.values:
        raise BorradorImpuestoDatosInvalidosError(
            "El tipo de impuesto no es válido.",
            field="tipo_impuesto",
        )
    return tipo


class BorradorImpuestoParametrizacionService:
    """
    Casos de uso de parametrización del borrador de impuestos.

    Métodos estáticos consumidos por :mod:`ewoa.contabilidad.views.borrador_impuesto`.
    """

    @staticmethod
    def listar_tipos_impuesto(user: AbstractUser) -> list[dict[str, Any]]:
        """
        Devuelve los tres tipos de declaración disponibles.

        Returns:
            Lista con ``tipo_impuesto``, ``descripcion``, ``formulario_dian`` y
            ``permite_envio_rpa`` (``True`` solo para IVA y Retención).
        """
        validar_permiso_configurar(user)
        return [
            {
                "tipo_impuesto": choice.value,
                "descripcion": str(choice.label),
                "formulario_dian": FORMULARIO_DIAN_POR_TIPO.get(choice.value, ""),
                "permite_envio_rpa": choice.value
                in (
                    TipoImpuestoBorradorChoices.IVA,
                    TipoImpuestoBorradorChoices.RETENCION,
                ),
            }
            for choice in TipoImpuestoBorradorChoices
        ]

    @staticmethod
    def listar_casillas(
        user: AbstractUser,
        *,
        tipo_impuesto: int,
    ) -> dict[str, Any]:
        """
        Lista todas las casillas del formulario con su fórmula actual (si existe).

        Args:
            user: Usuario autenticado con permiso de configuración.
            tipo_impuesto: 1=IVA, 2=Retención, 3=ICA.

        Returns:
            Dict con ``tipo_impuesto``, ``formulario_dian``, ``casillas`` y ``total``.
            Cada casilla incluye ``formula`` (vacía si aún no se parametrizó).
        """
        validar_permiso_configurar(user)
        tipo = _parse_tipo_impuesto(tipo_impuesto)

        casillas = (
            BorradorImpuestoCasilla.objects.filter(tipo_impuesto=tipo)
            .select_related("parametrizacion")
            .order_by("orden", "numero_casilla")
        )

        filas = []
        for casilla in casillas:
            param = getattr(casilla, "parametrizacion", None)
            filas.append(
                {
                    "id": casilla.id,
                    "tipo_impuesto": casilla.tipo_impuesto,
                    "numero_casilla": casilla.numero_casilla,
                    "concepto": casilla.concepto,
                    "seccion": casilla.seccion,
                    "orden": casilla.orden,
                    "es_parametrizable": casilla.es_parametrizable,
                    "grupo_concepto": casilla.grupo_concepto or None,
                    "tipo_par": casilla.tipo_par or None,
                    "formula": param.formula if param else "",
                    "parametrizacion_id": param.id if param else None,
                }
            )

        return {
            "tipo_impuesto": tipo,
            "formulario_dian": FORMULARIO_DIAN_POR_TIPO.get(tipo, ""),
            "casillas": filas,
            "total": len(filas),
        }

    @staticmethod
    @transaction.atomic
    def guardar_parametrizaciones(
        user: AbstractUser,
        *,
        tipo_impuesto: int,
        parametrizaciones: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Crea o actualiza fórmulas para un lote de casillas del mismo tipo.

        Args:
            user: Usuario autenticado con permiso de configuración.
            tipo_impuesto: Tipo de formulario (1, 2 o 3).
            parametrizaciones: Lista de ``{casilla_id, formula}``. ``formula`` vacía
                borra la expresión (diligenciamiento manual en Fase 2).

        Returns:
            ``tipo_impuesto``, ``guardadas`` (conteo) y ``message``.

        Raises:
            BorradorImpuestoDatoRequeridoError: Lista vacía o sin ``casilla_id``.
            BorradorImpuestoCasillaNoEncontradaError: Id inexistente o de otro tipo.
            BorradorImpuestoCasillaNoParametrizableError: Fórmula en casilla DIAN.
            BorradorImpuestoFormulaInvalidaError: Sintaxis o cuenta PUC inválida.
        """
        validar_permiso_configurar(user)
        tipo = _parse_tipo_impuesto(tipo_impuesto)

        if not parametrizaciones:
            raise BorradorImpuestoDatoRequeridoError(field="parametrizaciones")

        guardadas = 0
        for item in parametrizaciones:
            casilla_id = item.get("casilla_id")
            if not casilla_id:
                raise BorradorImpuestoDatoRequeridoError(field="casilla_id")

            try:
                casilla = BorradorImpuestoCasilla.objects.get(
                    pk=int(casilla_id),
                    tipo_impuesto=tipo,
                )
            except (BorradorImpuestoCasilla.DoesNotExist, TypeError, ValueError) as exc:
                raise BorradorImpuestoCasillaNoEncontradaError() from exc

            formula_raw = item.get("formula", "")
            formula = str(formula_raw).strip() if formula_raw is not None else ""

            if formula and not casilla.es_parametrizable:
                raise BorradorImpuestoCasillaNoParametrizableError(
                    casilla.numero_casilla,
                    casilla_id=casilla.id,
                )

            formula_norm = ""
            if formula:
                try:
                    formula_norm = validar_formula_parametrizacion(formula)
                except BorradorImpuestoFormulaInvalidaError as exc:
                    err = (
                        (exc.detail.get("errors") or [{}])[0]
                        if isinstance(exc.detail, dict)
                        else {}
                    )
                    field = err.get("field")
                    raise BorradorImpuestoFormulaInvalidaError(
                        err.get("message", "Fórmula inválida."),
                        cuenta=field if field not in (None, "formula") else None,
                        casilla_id=casilla.id,
                    ) from exc

            param, _created = BorradorImpuestoParametrizacion.objects.get_or_create(
                casilla=casilla,
                defaults={"formula": formula_norm},
            )
            if param.formula != formula_norm:
                param.formula = formula_norm
                param.save(update_fields=["formula", "updated_at"])

            guardadas += 1

        return {
            "tipo_impuesto": tipo,
            "guardadas": guardadas,
            "message": "Parametrización guardada exitosamente",
        }
