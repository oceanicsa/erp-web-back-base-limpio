"""Agente de parametrización vía OceanicIA (POST /informe/analisis).

Misma URL, token y micro que el análisis IA de informes (consultasia-erpweb).
No usa Nefer ni /v1/parametrizacion/interpret.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ewoa.core.services.parametrizacion_agente.guia import (
    construir_progreso,
    prompt_sistema,
)
from ewoa.ia.services.access_service import IaAccessService
from ewoa.ia.services.ia_microservice_client import IaMicroserviceClient
from ewoa.ia.services.readonly_query_service import json_safe_value

logger = logging.getLogger(__name__)

_MENSAJE_SIN_CONTRATO = (
    "No pude usar tu respuesta para avanzar en este paso. "
    "Prueba con una frase corta o pulsa una de las sugerencias."
)

INFORME_CODIGO = "parametrizacion_inicial_agente"
INFORME_TITULO = "Parametrización inicial conversacional"
MODULO_ACTIVO = "general"
_MAX_TEXTO_RESUMEN = 16_000


class ParametrizacionIaClient:
    @classmethod
    def interpretar(cls, payload: dict[str, Any]) -> dict[str, Any]:
        usuario_id = payload.get("usuario_id")
        if usuario_id is None:
            raise ValueError("usuario_id es requerido para consultar IA")

        mensaje = str(payload.get("mensaje") or "").strip()
        datos = cls._armar_datos(payload, mensaje)
        body = {
            "informe_codigo": INFORME_CODIGO,
            "informe_titulo": INFORME_TITULO,
            "contexto_negocio": IaAccessService.get_contexto_negocio(),
            "empresa_id": payload.get("empresa_id"),
            "usuario_id": int(usuario_id),
            "modulo_activo": MODULO_ACTIVO,
            "filtros": {
                "session_id": payload.get("session_id"),
                "mensaje_usuario": mensaje[:2000],
            },
            "filtros_resumen": mensaje[:500],
            "datos": datos,
        }
        crudo = IaMicroserviceClient.request_informe_analisis(body)
        return cls._mapear_respuesta(crudo)

    @classmethod
    def _armar_datos(cls, payload: dict[str, Any], mensaje: str) -> dict[str, Any]:
        historial = payload.get("historial") or []
        estado = payload.get("estado") or {}
        progreso = payload.get("progreso") or construir_progreso(estado)
        lineas = [
            "=== INSTRUCCIONES PARA EL MODELO ===",
            prompt_sistema(estado, progreso),
            "=== FIN INSTRUCCIONES ===",
            "",
            f"Mensaje actual del usuario: {mensaje or '(vacío)'}",
        ]
        if historial:
            lineas.append("Historial reciente de la conversación:")
            for item in historial[-10:]:
                rol = str(item.get("rol") or "").strip()
                contenido = str(item.get("contenido") or "").strip()
                if contenido:
                    lineas.append(f"- {rol}: {contenido}")
        lineas.append("Estado actual de slots de parametrización (JSON):")
        estado_json = json.dumps(
            json_safe_value(estado),
            ensure_ascii=False,
        )
        lineas.append(estado_json[:8000])
        texto = "\n".join(lineas)[:_MAX_TEXTO_RESUMEN]
        return {
            "texto_resumen": texto,
            "contexto_parametrizacion": json_safe_value(
                {
                    "mensaje": mensaje,
                    "historial": historial,
                    "estado": estado,
                    "catalogo_acciones": payload.get("catalogo_acciones") or [],
                    "tarifas_inc": payload.get("tarifas_inc") or [],
                    "session_id": payload.get("session_id"),
                    "progreso": progreso,
                    "instrucciones": prompt_sistema(estado, progreso),
                }
            ),
        }

    @classmethod
    def _mapear_respuesta(cls, data: dict[str, Any]) -> dict[str, Any]:
        if cls._es_contrato_parametrizacion(data):
            return cls._contrato_desde_raiz(data)

        anidado = data.get("resultado_parametrizacion")
        if isinstance(anidado, dict) and cls._es_contrato_parametrizacion(anidado):
            return cls._contrato_desde_raiz(anidado)

        retro = (
            data.get("retroalimentacion")
            or data.get("feedback")
            or data.get("message")
            or ""
        )
        parsed = cls._parsear_json(str(retro).strip())
        if parsed and cls._es_contrato_parametrizacion(parsed):
            return cls._contrato_desde_raiz(parsed)

        mensaje = str(retro).strip()
        if not mensaje:
            resumen = str(data.get("resumen_corto") or "").strip()
            mensaje = resumen or "No obtuve respuesta del asistente."
        if not cls._parece_respuesta_parametrizacion(mensaje):
            mensaje = _MENSAJE_SIN_CONTRATO
        return {
            "message": mensaje,
            "extractions": [],
            "proposed_actions": [],
            "requires_confirmation": False,
            "listo_para_resumen": False,
            "confirma_pendiente": False,
        }

    @staticmethod
    def _es_contrato_parametrizacion(data: dict[str, Any]) -> bool:
        if not str(data.get("message") or "").strip():
            return False
        return (
            "proposed_actions" in data
            or "extractions" in data
            or "confirma_pendiente" in data
        )

    @staticmethod
    def _contrato_desde_raiz(data: dict[str, Any]) -> dict[str, Any]:
        return {
            "message": str(data.get("message") or "").strip(),
            "extractions": data.get("extractions") or [],
            "proposed_actions": data.get("proposed_actions") or [],
            "requires_confirmation": bool(data.get("requires_confirmation")),
            "listo_para_resumen": bool(data.get("listo_para_resumen")),
            "confirma_pendiente": bool(data.get("confirma_pendiente")),
        }

    @staticmethod
    def _parece_respuesta_parametrizacion(mensaje: str) -> bool:
        """Evita mostrar texto de informes de ventas como respuesta del agente."""
        norm = mensaje.lower()
        if "proposed_actions" in norm or "extractions" in norm:
            return True
        sospechosos = (
            "ventas",
            "periodo",
            "informe",
            "análisis de",
            "analisis de",
            "resultados de venta",
        )
        if any(palabra in norm for palabra in sospechosos):
            return False
        return len(mensaje) <= 900

    @staticmethod
    def _parsear_json(texto: str) -> dict[str, Any] | None:
        if not texto or texto[0] not in "{[":
            return None
        try:
            parsed = json.loads(texto)
        except json.JSONDecodeError:
            logger.debug("Retroalimentación IA no es JSON de parametrización")
            return None
        return parsed if isinstance(parsed, dict) else None
