"""
Texto legible para error_detalle (bandeja / API mensaje).
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from rest_framework.exceptions import APIException, ErrorDetail


def mensaje_usuario_desde_excepcion(exc: BaseException) -> str:
    if isinstance(exc, APIException):
        return _detalle_a_texto(exc.detail)
    if isinstance(exc, ValidationError):
        if hasattr(exc, "message_dict"):
            return _detalle_a_texto(exc.message_dict)
        if hasattr(exc, "messages"):
            return _detalle_a_texto(exc.messages)
    return str(exc).strip()


def _valor_legible(valor) -> str:
    if isinstance(valor, ErrorDetail):
        return str(valor).strip()
    if isinstance(valor, (list, tuple)):
        partes = [_valor_legible(x) for x in valor if x is not None]
        return "; ".join(p for p in partes if p)
    if isinstance(valor, dict):
        return _detalle_a_texto(valor)
    return str(valor).strip()


# pylint: disable-next=too-many-return-statements,too-many-branches
def _detalle_a_texto(
    detail,
) -> str:
    if detail is None:
        return ""
    if isinstance(detail, ErrorDetail):
        return str(detail).strip()
    if isinstance(detail, (list, tuple)):
        partes = [_detalle_a_texto(x) for x in detail if x is not None]
        return "; ".join(p for p in partes if p)
    if isinstance(detail, dict):
        if isinstance(detail.get("errors"), list):
            msgs = []
            for err in detail["errors"]:
                if not isinstance(err, dict) or err.get("message") is None:
                    continue
                texto = _valor_legible(err["message"])
                campo = err.get("field")
                if campo and str(campo) not in ("documento", ""):
                    texto = f"{campo}: {texto}"
                solucion = err.get("solution")
                if solucion:
                    sol = _valor_legible(solucion)
                    if sol:
                        texto = f"{texto}. {sol}"
                msgs.append(texto)
            if msgs:
                return "; ".join(msgs)
        if detail.get("message") is not None:
            return _valor_legible(detail["message"])
        partes = []
        for clave, valor in detail.items():
            if clave in ("code", "status_code"):
                continue
            texto = _detalle_a_texto(valor)
            if texto:
                partes.append(texto)
        return "; ".join(partes)
    texto = str(detail).strip()
    if texto.startswith("ErrorDetail"):
        # Representación cruda de DRF: extraer string entre comillas
        import re

        m = re.search(r"string='([^']*)'", texto)
        if m:
            return m.group(1)
    return texto
