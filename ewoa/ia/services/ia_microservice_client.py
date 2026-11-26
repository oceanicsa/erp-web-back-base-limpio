"""Cliente HTTP hacia el microservicio de IA (Nefer)."""

from __future__ import annotations

import logging
from typing import Any, Dict, List

import requests
from django.conf import settings

from ewoa.ia.errors.errores_ia import IaContratoMicroservicioError, IaMicroservicioError
from ewoa.ia.services.readonly_query_service import json_safe_value

logger = logging.getLogger(__name__)

_VALID_RESPONSE_TYPES = {"text", "query", "action"}

# Rondas del agente (0 = interpret inicial). El orchestrator rechaza depth > MAX_AGENT_DEPTH.
MAX_AGENT_DEPTH = 2


class IaMicroserviceClient:
    @staticmethod
    def _normalize_base_url(raw: str) -> str:
        """Quita sufijos repetidos si en .env pusieron la ruta completa del endpoint."""
        base = (raw or "").strip().rstrip("/")
        for suffix in (
            "/informe/analisis",
            "/v1/interpret",
            "/v1",
        ):
            if base.lower().endswith(suffix):
                base = base[: -len(suffix)].rstrip("/")
                break
        return base

    @staticmethod
    def _base_url() -> str:
        raw = getattr(settings, "IA_MICROSERVICE_URL", None) or ""
        return IaMicroserviceClient._normalize_base_url(raw)

    @staticmethod
    def _auth_headers() -> Dict[str, str]:
        token = (getattr(settings, "IA_MICROSERVICE_TOKEN", "") or "").strip()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if token:
            # Nefer / consultasiaerp espera x-api-token (no Bearer ni X-API-Key).
            headers["x-api-token"] = token
        return headers

    @staticmethod
    def _timeout() -> int:
        try:
            return int(getattr(settings, "IA_MICROSERVICE_TIMEOUT", 60))
        except (TypeError, ValueError):
            return 60

    @staticmethod
    def _agent_round_fields(depth: int) -> Dict[str, int]:
        """Profundidad de ronda para guardrails exactos en Nefer (0-based)."""
        return {
            "depth": int(depth),
            "max_depth": MAX_AGENT_DEPTH,
            "round": int(depth) + 1,
        }

    @classmethod
    def interpret(
        cls,
        *,
        pregunta: str,
        session_id: int,
        empresa_id: int | None,
        contexto_negocio: str,
        modulo_activo: str,
        historial: List[Dict[str, str]],
        depth: int = 0,
    ) -> Dict[str, Any]:
        payload = {
            "pregunta": pregunta,
            "session_id": session_id,
            "empresa_id": empresa_id,
            "contexto_negocio": contexto_negocio,
            "modulo_activo": modulo_activo,
            "historial": historial,
            **cls._agent_round_fields(depth),
        }
        return cls._post_and_normalize(
            "/v1/interpret",
            payload,
            fallback=cls._fallback_local(
                pregunta=pregunta,
            ),
        )

    @classmethod
    def continue_after_query(
        cls,
        *,
        pregunta: str,
        session_id: int,
        empresa_id: int | None,
        contexto_negocio: str,
        modulo_activo: str,
        historial: List[Dict[str, str]],
        resultados: Dict[str, Any],
        depth: int = 1,
    ) -> Dict[str, Any]:
        payload = {
            "type": "query_result",
            "pregunta_original": pregunta,
            "session_id": session_id,
            "empresa_id": empresa_id,
            "contexto_negocio": contexto_negocio,
            "modulo_activo": modulo_activo,
            "historial": historial,
            **cls._agent_round_fields(depth),
            "resultados": {
                "sql": resultados.get("sql"),
                "columnas": resultados.get("columnas"),
                "filas": resultados.get("filas"),
                "total_filas": resultados.get("total_filas"),
            },
        }
        return cls._post_and_normalize(
            "/v1/interpret",
            payload,
            fallback=cls._fallback_query_result(resultados=resultados),
        )

    @classmethod
    def continue_after_action(
        cls,
        *,
        pregunta: str,
        session_id: int,
        empresa_id: int | None,
        contexto_negocio: str,
        modulo_activo: str,
        historial: List[Dict[str, str]],
        action_name: str,
        params: Dict[str, Any],
        result: Dict[str, Any],
        depth: int = 1,
    ) -> Dict[str, Any]:
        payload = {
            "type": "action_result",
            "pregunta_original": pregunta,
            "session_id": session_id,
            "empresa_id": empresa_id,
            "contexto_negocio": contexto_negocio,
            "modulo_activo": modulo_activo,
            "historial": historial,
            **cls._agent_round_fields(depth),
            "action": {
                "action_name": action_name,
                "params": params,
                "result": result,
            },
        }
        return cls._post_and_normalize(
            "/v1/interpret",
            payload,
            fallback=cls._fallback_action_result(
                action_name=action_name,
                result=result,
            ),
        )

    @classmethod
    def analyze_report(
        cls,
        *,
        informe_codigo: str,
        informe_titulo: str,
        contexto_negocio: str,
        empresa_id: int | None,
        usuario_id: int,
        modulo_activo: str,
        filtros: Dict[str, Any],
        datos: Dict[str, Any],
        filtros_resumen: str = "",
        directrices_analisis: str = "",
    ) -> Dict[str, Any]:
        """Análisis IA sobre informe (POST /informe/analisis en OceanicIA)."""
        payload = {
            "informe_codigo": informe_codigo,
            "informe_titulo": informe_titulo,
            "contexto_negocio": contexto_negocio,
            "empresa_id": empresa_id,
            "usuario_id": usuario_id,
            "modulo_activo": modulo_activo,
            "filtros": filtros,
            "filtros_resumen": (filtros_resumen or "").strip(),
            "datos": datos,
        }
        directrices = (directrices_analisis or "").strip()
        if directrices:
            payload["directrices_analisis"] = directrices
        data = cls.request_informe_analisis(payload)
        return cls._normalize_analyze_report_response(data)

    @classmethod
    def request_informe_analisis(cls, payload: Dict[str, Any]) -> Dict[str, Any]:
        """POST /informe/analisis (OceanicIA); JSON crudo sin normalizar."""
        base = cls._base_url()
        if not base:
            raise IaMicroservicioError(
                motivo="IA_MICROSERVICE_URL no está configurado"
            )

        try:
            response = requests.post(
                f"{base}/informe/analisis",
                json=json_safe_value(payload),
                headers=cls._auth_headers(),
                timeout=cls._timeout(),
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            logger.warning("Error llamando analyze-report IA: %s", exc)
            raise IaMicroservicioError(motivo=str(exc)) from exc

        if not isinstance(data, dict):
            raise IaMicroservicioError(
                motivo="respuesta inválida del microservicio"
            )
        return data

    @classmethod
    def _normalize_analyze_report_response(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        retro = (
            data.get("retroalimentacion")
            or data.get("feedback")
            or data.get("message")
            or ""
        )
        retro = str(retro).strip()
        raw_acciones = data.get("acciones") or data.get("actions") or []
        if isinstance(raw_acciones, str):
            acciones = [line.strip() for line in raw_acciones.split("\n") if line.strip()]
        elif isinstance(raw_acciones, list):
            acciones = [str(item).strip() for item in raw_acciones if str(item).strip()]
        else:
            acciones = []

        if not retro and not acciones:
            raise IaContratoMicroservicioError(
                motivo="analyze-report requiere retroalimentacion o acciones"
            )

        resumen = str(
            data.get("resumen_corto") or data.get("resumen") or retro[:500]
        ).strip()

        return {
            "retroalimentacion": retro,
            "acciones": acciones,
            "resumen_corto": resumen,
        }

    @staticmethod
    def _fallback_analyze_report(
        *,
        informe_titulo: str,
        datos: Dict[str, Any],
    ) -> Dict[str, Any]:
        filas = datos.get("filas") or []
        total_filas = datos.get("total_filas")
        if total_filas is None and isinstance(filas, list):
            total_filas = len(filas)
        return {
            "retroalimentacion": (
                f"Vista preliminar del informe «{informe_titulo}». "
                f"Se recibieron {total_filas or 0} fila(s) para analizar. "
                "Configure IA_MICROSERVICE_URL para el análisis completo."
            ),
            "acciones": [
                "Defina meta de ventas para el próximo periodo según el resultado.",
                "Identifique productos o horarios con mayor potencial de crecimiento.",
            ],
            "resumen_corto": f"Análisis preliminar: {informe_titulo}.",
        }

    @classmethod
    def _post_and_normalize(
        cls,
        path: str,
        payload: Dict[str, Any],
        *,
        fallback: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        base = cls._base_url()
        if not base:
            if fallback is None:
                raise IaMicroservicioError(
                    motivo="IA_MICROSERVICE_URL no está configurado"
                )
            return cls._normalize_response(fallback)

        try:
            response = requests.post(
                f"{base}{path}",
                json=json_safe_value(payload),
                headers=cls._auth_headers(),
                timeout=cls._timeout(),
            )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise IaMicroservicioError(
                    motivo="respuesta inválida del microservicio"
                )
            return cls._normalize_response(data)
        except requests.RequestException as exc:
            logger.warning("Error llamando microservicio IA: %s", exc)
            raise IaMicroservicioError(motivo=str(exc)) from exc

    @classmethod
    def _normalize_response(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        normalized = dict(data)
        response_type = str(normalized.get("type") or "").strip().lower()

        if not response_type:
            response_type = cls._infer_legacy_type(normalized)
            if response_type:
                normalized["type"] = response_type

        if response_type not in _VALID_RESPONSE_TYPES:
            raise IaContratoMicroservicioError(
                motivo=f"type inválido o ausente: {response_type or 'None'}"
            )

        if response_type == "text":
            message = (
                normalized.get("message")
                or normalized.get("respuesta")
                or normalized.get("text")
            )
            if not message:
                raise IaContratoMicroservicioError(
                    motivo="type=text requiere 'message'"
                )
            normalized["message"] = str(message)
            return normalized

        if response_type == "query":
            sql = normalized.get("sql") or normalized.get("query")
            if not sql:
                raise IaContratoMicroservicioError(motivo="type=query requiere 'sql'")
            normalized["sql"] = str(sql)
            normalized["requires_confirmation"] = bool(
                normalized.get("requires_confirmation", True)
            )
            return normalized

        action_name = normalized.get("action_name") or normalized.get("report_code")
        if not action_name:
            raise IaContratoMicroservicioError(
                motivo="type=action requiere 'action_name'"
            )
        params = normalized.get("params") or normalized.get("provided_params") or {}
        if not isinstance(params, dict):
            raise IaContratoMicroservicioError(
                motivo="type=action requiere 'params' como objeto"
            )
        normalized["action_name"] = str(action_name)
        normalized["params"] = params
        return normalized

    @staticmethod
    def _infer_legacy_type(data: Dict[str, Any]) -> str:
        legacy_action = str(data.get("action") or "").strip().lower()
        if legacy_action == "sql":
            return "query"
        if legacy_action == "report":
            return "action"
        if legacy_action in {"dashboard", "clarify", "direct_answer", "text", "chat"}:
            return "text"
        if data.get("sql") or data.get("query"):
            return "query"
        if data.get("action_name") or data.get("report_code"):
            return "action"
        if data.get("message") or data.get("respuesta"):
            return "text"
        return ""

    @staticmethod
    def _fallback_local(
        *,
        pregunta: str,
    ) -> Dict[str, Any]:
        """Respuesta mínima cuando el microservicio no está configurado (desarrollo)."""
        texto = pregunta.lower()
        if any(
            k in texto
            for k in (
                "dashboard",
                "ventas hoy",
                "ventas del día",
                "recaudos",
                "kpi",
                "indicador",
            )
        ):
            return {
                "type": "action",
                "action_name": "dashboard_summary",
                "params": {
                    "indicadores": [
                        "ventas_kpi",
                        "inventario_kpi",
                        "ventas_semana",
                    ]
                },
                "message": "Voy a consultar el dashboard del ERP para responder.",
            }
        return {
            "type": "text",
            "intent": "clarify",
            "message": (
                "El motor de IA no está configurado en este entorno. "
                "Indique si desea consultar productos, terceros o indicadores del dashboard."
            ),
        }

    @staticmethod
    def _fallback_query_result(*, resultados: Dict[str, Any]) -> Dict[str, Any]:
        total = resultados.get("total_filas", 0)
        columnas = resultados.get("columnas") or []
        filas = resultados.get("filas") or []
        preview = ""
        if columnas and filas:
            primera = filas[0]
            pares = []
            for idx, columna in enumerate(columnas[:5]):
                valor = primera[idx] if idx < len(primera) else None
                pares.append(f"{columna}: {valor}")
            preview = " Primer resultado: " + ", ".join(pares) + "."
        return {
            "type": "text",
            "message": f"Consulta ejecutada correctamente. Se encontraron {total} fila(s).{preview}",
        }

    @staticmethod
    def _fallback_action_result(
        *,
        action_name: str,
        result: Dict[str, Any],
    ) -> Dict[str, Any]:
        if action_name == "dashboard_summary":
            snapshot = result.get("dashboard_snapshot") or {}
            ventas = snapshot.get("ventas_kpi") or {}
            inventario = snapshot.get("inventario_kpi") or {}
            return {
                "type": "text",
                "intent": "dashboard",
                "message": (
                    "Indicadores del dashboard: "
                    f"ventas hoy {ventas.get('hoy', 0):,.2f}, "
                    f"ventas mes {ventas.get('mes', 0):,.2f}, "
                    f"valor inventario {inventario.get('valor_total', 0):,.2f}."
                ),
            }
        if result.get("report_status") == "generated_and_delivered":
            return {
                "type": "text",
                "intent": "report",
                "message": str(
                    result.get("message") or "Reporte generado y entregado."
                ),
            }
        return {
            "type": "text",
            "message": str(
                result.get("message")
                or f"La accion '{action_name}' se ejecuto correctamente."
            ),
        }
