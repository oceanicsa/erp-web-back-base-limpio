"""Resuelve datos de informe en el ERP a partir de informe_codigo + filtros."""

from __future__ import annotations

import logging
from typing import Any, Dict

from ewoa.ia.errors.errores_ia import (
    IaInformeAnalisisInvalidoError,
    MENSAJE_ANALISIS_SIN_DATOS,
)
from ewoa.ia.services.informe_ia_resolver.handlers import INFORME_IA_HANDLERS

logger = logging.getLogger(__name__)

_PLACEHOLDER_MARCADORES = (
    "Analice según estos criterios",
    "totales visibles en exportación",
)


def datos_requieren_resolucion(
    informe_codigo: str,
    datos: Dict[str, Any] | None,
) -> bool:
    if not informe_codigo.strip():
        return False
    if not datos:
        return True
    filas = datos.get("filas")
    if isinstance(filas, list) and filas:
        return False
    totales = datos.get("totales")
    if isinstance(totales, dict) and totales:
        return False
    texto = (datos.get("texto_resumen") or "").strip()
    if texto and not any(m in texto for m in _PLACEHOLDER_MARCADORES):
        return False
    return True


class InformeIaDatosResolver:
    @classmethod
    def resolver(
        cls,
        *,
        request,
        user,
        informe_codigo: str,
        filtros: Dict[str, Any] | None,
    ) -> Dict[str, Any]:
        codigo = (informe_codigo or "").strip()
        handler = INFORME_IA_HANDLERS.get(codigo)
        if not handler:
            raise IaInformeAnalisisInvalidoError(
                motivo=f"informe «{codigo}» sin resolver de datos en el ERP",
                field="informe_codigo",
            )
        try:
            return handler(request, user, filtros or {})
        except IaInformeAnalisisInvalidoError:
            raise
        except Exception as exc:
            logger.exception(
                "IA resolver fallo informe=%s",
                codigo,
            )
            raise IaInformeAnalisisInvalidoError(
                motivo="no se pudieron obtener datos del informe",
                field="filtros",
                mensaje_usuario=MENSAJE_ANALISIS_SIN_DATOS,
            ) from exc
