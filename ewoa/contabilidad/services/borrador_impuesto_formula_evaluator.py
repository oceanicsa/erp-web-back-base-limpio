"""
Evaluación segura de fórmulas de parametrización (Fase 2).

Sustituye tokens PUC por saldos ``Decimal`` y evalúa la expresión con ``ast``
(whitelist de operadores aritméticos). No usa ``eval()`` libre.
"""

from __future__ import annotations
from django.utils.translation import gettext as _

import ast
import operator
import re
from decimal import Decimal, InvalidOperation

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoFormulaEvaluacionError,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_puc_resolver import (
    _PATRON_REFERENCIA_EXPLICITA,
    _PATRON_REFERENCIA_SUELTA,
    _RANGO_PUC,
    ReferenciaCuenta,
    clave_rango_puc,
    obtener_codigos_puc_activos,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_validator import (
    _normalizar_formula,
)

_BINARIOS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARIOS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _formato_saldo(saldos: dict[str, Decimal], clave: str) -> str:
    return format(saldos.get(clave, Decimal("0")), "f")


def _sustituir_referencias_puc(formula: str, saldos: dict[str, Decimal]) -> str:
    """Reemplaza cuentas PUC por saldos; conserva cifras literales."""
    puc_codigos = obtener_codigos_puc_activos()

    def _reemplazar_rango(match: re.Match[str]) -> str:
        desde = match.group(1)
        hasta = match.group(2)
        naturaleza = match.group(3).upper() if match.group(3) else None
        clave = clave_rango_puc(desde, hasta, naturaleza)
        return _formato_saldo(saldos, clave)

    def _reemplazar_explicita(match: re.Match[str]) -> str:
        codigo = match.group(1)
        naturaleza = match.group(2).upper() if match.group(2) else None
        ref = ReferenciaCuenta(codigo=codigo, naturaleza_forzada=naturaleza)
        return _formato_saldo(saldos, ref.clave_saldo())

    def _reemplazar_suelta(match: re.Match[str]) -> str:
        codigo = match.group(1)
        naturaleza = match.group(2).upper() if match.group(2) else None
        ref = ReferenciaCuenta(codigo=codigo, naturaleza_forzada=naturaleza)
        clave = ref.clave_saldo()
        if codigo not in puc_codigos and clave not in saldos:
            return match.group(0)
        return _formato_saldo(saldos, clave)

    expr = _RANGO_PUC.sub(_reemplazar_rango, formula)
    expr = _PATRON_REFERENCIA_EXPLICITA.sub(_reemplazar_explicita, expr)
    return _PATRON_REFERENCIA_SUELTA.sub(_reemplazar_suelta, expr)


def _evaluar_ast(nodo: ast.AST) -> Decimal:
    """Evalúa un subárbol AST permitido y devuelve ``Decimal``."""
    if isinstance(nodo, ast.Expression):
        return _evaluar_ast(nodo.body)
    if isinstance(nodo, ast.Constant):
        if isinstance(nodo.value, bool) or nodo.value is None:
            raise BorradorImpuestoFormulaEvaluacionError(
                "La fórmula contiene valores no permitidos."
            )
        try:
            return Decimal(str(nodo.value))
        except (InvalidOperation, ValueError) as exc:
            raise BorradorImpuestoFormulaEvaluacionError(
                "La fórmula contiene un número no válido."
            ) from exc
    if isinstance(nodo, ast.BinOp):
        op = _BINARIOS.get(type(nodo.op))
        if op is None:
            raise BorradorImpuestoFormulaEvaluacionError(
                "La fórmula contiene un operador no permitido."
            )
        izq = _evaluar_ast(nodo.left)
        der = _evaluar_ast(nodo.right)
        if isinstance(nodo.op, ast.Div) and der == 0:
            raise BorradorImpuestoFormulaEvaluacionError(
                _("La fórmula divide por cero.")
            )
        return Decimal(str(op(izq, der)))
    if isinstance(nodo, ast.UnaryOp):
        op = _UNARIOS.get(type(nodo.op))
        if op is None:
            raise BorradorImpuestoFormulaEvaluacionError(
                "La fórmula contiene un operador no permitido."
            )
        return Decimal(str(op(_evaluar_ast(nodo.operand))))
    raise BorradorImpuestoFormulaEvaluacionError(
        "La fórmula contiene una expresión no permitida."
    )


def evaluar_formula_parametrizacion(
    formula: str,
    saldos: dict[str, Decimal],
) -> Decimal:
    """
    Evalúa una fórmula ya validada sintácticamente (Fase 1).

    Ante errores aritméticos (p. ej. división por cero) o de evaluación,
    devuelve ``0`` para no bloquear el cálculo del borrador.

    Args:
        formula: Expresión con códigos PUC y operadores.
        saldos: Mapa clave de referencia → saldo del período.

    Returns:
        Resultado redondeado a 2 decimales, o ``0`` si no se puede evaluar.
    """
    texto = _normalizar_formula(formula)
    if not texto:
        return Decimal("0.00")
    sustituida = _sustituir_referencias_puc(texto, saldos)
    try:
        arbol = ast.parse(sustituida, mode="eval")
        resultado = _evaluar_ast(arbol)
    except (
        BorradorImpuestoFormulaEvaluacionError,
        SyntaxError,
        TypeError,
        ValueError,
        InvalidOperation,
        ZeroDivisionError,
        OverflowError,
        ArithmeticError,
    ):
        return Decimal("0.00")
    return resultado.quantize(Decimal("0.01"))
