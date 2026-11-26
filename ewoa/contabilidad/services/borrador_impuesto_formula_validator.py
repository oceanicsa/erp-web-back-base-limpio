"""
Validación de fórmulas de parametrización (Fase 1).

Reglas:
    - Caracteres: dígitos, ``+ - * / ( ) . @ D C :`` y espacios.
      Alias UI: ``×`` → ``*``, ``÷`` → ``/``, ``,`` → ``.``.
    - Cuentas: ``@1100``, ``@1100:D``, ``@1100:C`` o código PUC con sufijo opcional.
    - No se admiten rangos de cuentas con ``..``.
    - Cifras literales: números que no son cuenta PUC (p. ej. ``2000`` en ``@1100+2000``)
      o expresiones como ``5``, ``0.19``, ``27*0.19``.
    - Fórmula vacía: válida (diligenciamiento manual en preview).
"""

from __future__ import annotations

import ast
import re

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoFormulaInvalidaError,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_puc_resolver import (
    _PATRON_REFERENCIA_EXPLICITA,
    _PATRON_REFERENCIA_SUELTA,
    _RANGO_PUC,
    extraer_referencias_cuenta,
    obtener_codigos_puc_activos,
)

_CARACTERES_PERMITIDOS = re.compile(r"^[0-9+\-*/().\s.@DC:]+$")
_OPERADORES_BINARIOS_PERMITIDOS = (ast.Add, ast.Sub, ast.Mult, ast.Div)
_OPERADORES_UNARIOS_PERMITIDOS = (ast.UAdd, ast.USub)


def extraer_tokens_cuenta(formula: str) -> list[str]:
    """Devuelve códigos PUC sueltos referenciados como cuentas."""
    return [ref.codigo for ref in extraer_referencias_cuenta(formula)]


def _normalizar_formula(formula: str) -> str:
    """Unifica operadores, @ y separador decimal al formato interno ASCII."""
    texto = str(formula).strip()
    for origen, destino in (
        ("×", "*"),
        ("÷", "/"),
        (",", "."),
        ("＠", "@"),
        ("＋", "+"),
        ("－", "-"),
        ("−", "-"),
        ("–", "-"),
        ("．", "."),
    ):
        texto = texto.replace(origen, destino)
    return _normalizar_sufijos_naturaleza(texto)


def _normalizar_sufijos_naturaleza(texto: str) -> str:
    """Normaliza ``:d`` / ``:c`` a mayúsculas en referencias PUC."""

    def _reemplazar_explicita(match: re.Match[str]) -> str:
        codigo = match.group(1)
        naturaleza = match.group(2)
        if naturaleza:
            return f"@{codigo}:{naturaleza.upper()}"
        return f"@{codigo}"

    def _reemplazar_suelta(match: re.Match[str]) -> str:
        codigo = match.group(1)
        naturaleza = match.group(2)
        if naturaleza:
            return f"{codigo}:{naturaleza.upper()}"
        return codigo

    texto = _PATRON_REFERENCIA_EXPLICITA.sub(_reemplazar_explicita, texto)
    return _PATRON_REFERENCIA_SUELTA.sub(_reemplazar_suelta, texto)


def _formula_para_validar_sintaxis(texto: str) -> str:
    """Reemplaza referencias PUC por cero; deja cifras literales para validar aritmética."""
    puc_codigos = obtener_codigos_puc_activos()

    def _reemplazar_suelta(match: re.Match[str]) -> str:
        codigo = match.group(1)
        if codigo not in puc_codigos:
            return match.group(0)
        return "0"

    expr = _RANGO_PUC.sub("0", texto)
    expr = _PATRON_REFERENCIA_EXPLICITA.sub("0", expr)
    return _PATRON_REFERENCIA_SUELTA.sub(_reemplazar_suelta, expr)


def _validar_nodo_ast_permitido(nodo: ast.AST) -> None:
    if isinstance(nodo, ast.Expression):
        _validar_nodo_ast_permitido(nodo.body)
        return
    if isinstance(nodo, ast.Constant):
        if isinstance(nodo.value, bool) or nodo.value is None:
            raise BorradorImpuestoFormulaInvalidaError(
                "La fórmula contiene valores no permitidos."
            )
        if not isinstance(nodo.value, (int, float)):
            raise BorradorImpuestoFormulaInvalidaError(
                "La fórmula contiene valores no permitidos."
            )
        return
    if isinstance(nodo, ast.BinOp):
        if type(nodo.op) not in _OPERADORES_BINARIOS_PERMITIDOS:
            raise BorradorImpuestoFormulaInvalidaError(
                "La fórmula contiene un operador no permitido."
            )
        _validar_nodo_ast_permitido(nodo.left)
        _validar_nodo_ast_permitido(nodo.right)
        return
    if isinstance(nodo, ast.UnaryOp):
        if type(nodo.op) not in _OPERADORES_UNARIOS_PERMITIDOS:
            raise BorradorImpuestoFormulaInvalidaError(
                "La fórmula contiene un operador no permitido."
            )
        _validar_nodo_ast_permitido(nodo.operand)
        return
    raise BorradorImpuestoFormulaInvalidaError(
        "La fórmula contiene una expresión no permitida."
    )


def _validar_sintaxis_aritmetica(texto: str) -> None:
    """Valida que la fórmula sea una expresión aritmética con +, -, *, /."""
    expr = _formula_para_validar_sintaxis(texto)
    try:
        arbol = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise BorradorImpuestoFormulaInvalidaError(
            "La fórmula no es una expresión aritmética válida."
        ) from exc
    _validar_nodo_ast_permitido(arbol)


def _validar_referencias(formula: str, puc_codigos: set[str]) -> None:
    for ref in extraer_referencias_cuenta(formula, puc_codigos):
        if ref.codigo not in puc_codigos:
            raise BorradorImpuestoFormulaInvalidaError(
                f"La cuenta contable '{ref.codigo}' no existe en el plan de cuentas.",
                cuenta=ref.codigo,
            )


def validar_formula_parametrizacion(formula: str) -> str:
    """
    Valida sintaxis y existencia de cuentas PUC; devuelve fórmula normalizada.

    Raises:
        BorradorImpuestoFormulaInvalidaError: Sintaxis o referencia PUC inválida.
    """
    if formula is None:
        return ""
    texto = _normalizar_formula(formula)
    if not texto:
        return ""

    if not _CARACTERES_PERMITIDOS.match(texto):
        raise BorradorImpuestoFormulaInvalidaError(
            "La fórmula contiene caracteres no permitidos."
        )

    if ".." in texto:
        raise BorradorImpuestoFormulaInvalidaError(
            "Los rangos de cuentas con '..' no están permitidos."
        )

    puc_codigos = obtener_codigos_puc_activos()
    _validar_referencias(texto, puc_codigos)
    _validar_sintaxis_aritmetica(texto)

    return texto
