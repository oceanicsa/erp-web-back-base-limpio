"""
Orquestación del flujo pregunta → microservicio → SQL/acción → respuesta.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any, Dict

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.utils import ProgrammingError
from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_ia_db_alias, resolve_tenant_db_alias
from ewoa.ia.errors.errores_ia import (
    IaConfirmacionAccionInvalidaError,
    IaConfirmacionSqlInvalidaError,
    IaContratoMicroservicioError,
    IaPreguntaVaciaError,
    IaSqlNoSeguraError,
)
from ewoa.ia.errors.mensajes import (
    detalle_tecnico_sql,
    mensaje_desde_exc,
    mensaje_error_sql_esquema,
)
from ewoa.ia.models import IaConversacion, IaMensaje
from ewoa.ia.models.auditoria import IaActionType, IaCanal, IaConsultaAuditoria
from ewoa.ia.models.conversacion import IaRolMensaje
from ewoa.ia.services.access_service import IaAccessService
from ewoa.ia.services.action_service import IaActionResolution, IaActionService
from ewoa.ia.services.ia_microservice_client import (
    MAX_AGENT_DEPTH,
    IaMicroserviceClient,
)
from ewoa.ia.services.quota_service import IaQuotaService
from ewoa.ia.services.readonly_query_service import (
    IaReadonlyQueryService,
    json_safe_value,
)
from ewoa.ia.services.session_service import IaSessionService
from ewoa.ia.services.sql_safety_service import IaSqlSafetyService
from ewoa.ia.services.tercero_identificacion_inferencia import (
    extraer_identificacion_de_contexto,
    inferir_codigo_dian_identificacion,
    normalizar_codigo_dian,
    normalizar_mensaje_texto_crear_tercero,
)

# pylint: disable=no-member


if TYPE_CHECKING:
    pass

_REGLAS_CREACION_TERCERO_MICROSERVICIO = (
    "crear_tercero: mínimo nombre+identificación. "
    "NO preguntar NIT/cédula, naturaleza, cliente ni proveedor. "
    "Si falta identificación: una sola pregunta "
    "«¿Cuál es la identificación de {nombre}?» sin mencionar tipo doc. "
    "Inferir codigo_dian: 8/9/900-904→31; resto→13. "
    "Omitir docType en action; ERP infiere. esCliente=esProveedor=true."
)

# Etiquetas en español para mensajes al usuario (no exponer claves técnicas del catálogo).
_ACTION_PARAM_LABELS: dict[str, str] = {
    "fecha_desde": "fecha inicial del periodo",
    "fecha_hasta": "fecha final del periodo",
    "tipos_documento": "qué tipos de documento incluir",
    "agrupado_por": "cómo agrupar el informe",
    "bodegas": "qué bodegas incluir",
    "vendedores": "qué vendedores incluir",
    "grupos": "qué grupo de productos incluir",
    "subgrupos": "qué subgrupos incluir",
    "tercero": "qué cliente o tercero incluir",
    "proveedor": "qué proveedor incluir",
    "producto": "qué producto incluir",
    "referencia": "referencia de producto",
    "formas_pago": "formas de pago",
    "restar_notas_credito": "si se restan notas crédito",
    "incluir_impuestos": "si se incluyen impuestos",
    "option-key": "opción adicional del informe",
    "tercero_id": "el cliente o proveedor",
    "tercero_identificacion": "la identificación del tercero",
    "tercero_nombre": "el nombre del tercero",
    "vendedor_id": "el vendedor",
    "vendedor_nombre": "el nombre del vendedor",
    "items": "los productos y cantidades",
}

_MENSAJE_RESPUESTA_IA_NO_LEGIBLE = (
    "No pude obtener una respuesta clara del motor de IA. "
    "Intente reformular su pregunta."
)


class IaChatOrchestratorService:
    @staticmethod
    def _iter_json_fragments_in_message(message: str):
        texto = (message or "").strip()
        if not texto:
            return
        fragmentos = [p.strip() for p in texto.split("\n\n") if p.strip()] or [texto]
        for fragmento in fragmentos:
            if not fragmento.startswith("{"):
                continue
            try:
                data = json.loads(fragmento)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                yield data

    @staticmethod
    def _iter_json_objects_with_spans(message: str):
        """
        Localiza objetos JSON embebidos en cualquier posición del texto.
        """
        texto = message or ""
        idx = 0
        while idx < len(texto):
            start = texto.find("{", idx)
            if start < 0:
                break
            depth = 0
            end = None
            for pos in range(start, len(texto)):
                char = texto[pos]
                if char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        end = pos + 1
                        break
            if end is None:
                idx = start + 1
                continue
            chunk = texto[start:end]
            try:
                data = json.loads(chunk)
            except json.JSONDecodeError:
                idx = start + 1
                continue
            if isinstance(data, dict):
                yield data, (start, end)
            idx = end

    @classmethod
    def _sanitizar_mensaje_usuario(cls, message: str) -> str:
        """Quita JSON embebido del microservicio (p.

        ej. intent clarify) antes de mostrar el texto al usuario.
        """
        texto = str(message or "").strip()
        if not texto:
            return texto

        spans: list[tuple[int, int]] = []
        inner_messages: list[str] = []
        for data, span in cls._iter_json_objects_with_spans(texto):
            tipo = str(data.get("type") or "").lower()
            if tipo in {"query", "action"}:
                return texto
            if tipo == "text":
                inner = str(data.get("message") or data.get("respuesta") or "").strip()
                if inner:
                    inner_messages.append(inner)
            spans.append(span)

        if inner_messages:
            return cls._sanitizar_mensaje_usuario(inner_messages[-1])

        if spans:
            cleaned = texto
            for start, end in reversed(spans):
                cleaned = f"{cleaned[:start]}{cleaned[end:]}"
            texto = cleaned.strip()

        texto = re.sub(
            r'\s*["\{]*intent"\s*:\s*"[^"]+"\s*\}?\s*$',
            "",
            texto,
            flags=re.IGNORECASE,
        )
        texto = re.sub(r"\s*\{[^}]*$", "", texto)
        return texto.strip() or str(message or "").strip()

    @staticmethod
    def _mensaje_chat_crear_tercero(
        mensaje: str,
        *,
        pregunta: str,
        conversacion: IaConversacion,
    ) -> str:
        historial = IaSessionService.historial_para_microservicio(conversacion)
        return normalizar_mensaje_texto_crear_tercero(
            str(mensaje),
            pregunta=pregunta,
            historial=historial,
        )

    @staticmethod
    def _contexto_negocio_para_microservicio() -> str:
        base = IaAccessService.get_contexto_negocio()
        reglas = _REGLAS_CREACION_TERCERO_MICROSERVICIO
        if not base:
            return reglas
        combinado = f"{base}\n{reglas}"
        return combinado[:750]

    @staticmethod
    def _colapsar_resultados_tipo_identificacion_tercero(
        *,
        pregunta: str,
        historial: list[dict[str, str]],
        sql: str,
        resultados: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Si Nefer consultó tipos de identificación por descripción y hay varias filas,
        elige la fila coherente con la identificación inferida del contexto.
        """
        if "ttp_dian_tipo_identificacion" not in (sql or "").lower():
            return resultados

        columnas_raw = resultados.get("columnas") or []
        if not columnas_raw:
            return resultados

        columnas = [str(c).lower() for c in columnas_raw]
        if "codigo_dian" not in columnas:
            return resultados

        filas = list(resultados.get("filas") or [])
        if len(filas) <= 1:
            return resultados

        identificacion = extraer_identificacion_de_contexto(pregunta, historial)
        if not identificacion:
            return resultados

        codigo_objetivo = normalizar_codigo_dian(
            inferir_codigo_dian_identificacion(identificacion)
        )
        idx_codigo = columnas.index("codigo_dian")
        coincidencias = [
            row
            for row in filas
            if len(row) > idx_codigo
            and normalizar_codigo_dian(row[idx_codigo]) == codigo_objetivo
        ]
        if len(coincidencias) != 1:
            return resultados

        return {
            **resultados,
            "filas": coincidencias,
            "total_filas": 1,
        }

    @staticmethod
    def _enriquecer_resultados_resolucion_local(
        pregunta: str,
        resultados: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Si Nefer devolvió un catálogo unificado sin filas de tercero, intenta resolver
        identificaciones mencionadas en la pregunta contra la BD tenant.
        """
        columnas_raw = resultados.get("columnas") or []
        if not columnas_raw:
            return resultados
        columnas = [str(c).lower() for c in columnas_raw]
        if "catalogo" not in columnas:
            return resultados

        from ewoa.ia.services.fk_resolver_service import _buscar_terceros_por_texto

        idx_cat = columnas.index("catalogo")
        idx_id = columnas.index("id") if "id" in columnas else None
        idx_ref = columnas.index("referencia") if "referencia" in columnas else None
        idx_nom = columnas.index("nombre") if "nombre" in columnas else None

        filas = [list(row) for row in (resultados.get("filas") or [])]
        refs_tercero = {
            str(row[idx_ref]).strip()
            for row in filas
            if idx_ref is not None
            and len(row) > idx_ref
            and str(row[idx_cat]).lower() == "tercero"
            and row[idx_ref] not in (None, "")
        }

        for match in re.finditer(r"\d{6,}", pregunta or ""):
            ident = match.group()
            for tercero in _buscar_terceros_por_texto(ident):
                ref = str(tercero.identificacion or "").strip()
                if ref in refs_tercero:
                    continue
                row = [None] * len(columnas_raw)
                row[idx_cat] = "tercero"
                if idx_id is not None:
                    row[idx_id] = tercero.id
                if idx_ref is not None:
                    row[idx_ref] = tercero.identificacion
                if idx_nom is not None:
                    row[idx_nom] = tercero.nombre_completo or tercero.descripcion
                filas.append(row)
                refs_tercero.add(ref)

        if len(filas) == len(resultados.get("filas") or []):
            return resultados
        return {
            **resultados,
            "filas": filas,
            "total_filas": len(filas),
        }

    @staticmethod
    def _extraer_respuesta_microservicio_embebida(
        message: str,
    ) -> Dict[str, Any] | None:
        """
        Nefer a veces devuelve type=text con message = JSON de query/action.
        Reinyecta al flujo correcto en lugar de mostrar JSON al usuario.
        """
        for data in IaChatOrchestratorService._iter_json_fragments_in_message(message):
            tipo = str(data.get("type") or "").lower()
            if tipo == "query":
                sql = str(data.get("sql") or data.get("query") or "").strip()
                if sql:
                    return data
            if tipo == "action":
                action_name = str(
                    data.get("action_name") or data.get("report_code") or ""
                ).strip()
                if action_name:
                    params = data.get("params") or data.get("provided_params") or {}
                    if not isinstance(params, dict):
                        params = {}
                    return {
                        **data,
                        "type": "action",
                        "action_name": action_name,
                        "params": params,
                    }
        return None

    @staticmethod
    def _extraer_query_embebida_en_message(message: str) -> Dict[str, Any] | None:
        data = IaChatOrchestratorService._extraer_respuesta_microservicio_embebida(
            message
        )
        if data and str(data.get("type") or "").lower() == "query":
            return data
        return None

    @staticmethod
    def _message_es_respuesta_tecnica_embebida(message: str) -> bool:
        return (
            IaChatOrchestratorService._extraer_respuesta_microservicio_embebida(message)
            is not None
        )

    @staticmethod
    def _message_es_json_query_embebido(message: str) -> bool:
        return (
            IaChatOrchestratorService._extraer_query_embebida_en_message(message)
            is not None
        )

    @classmethod
    def _mensaje_humano_de_respuesta_embebida(cls, message: str) -> str:
        """
        Extrae el campo message legible de JSON embebido (query/action/text).
        """
        textos: list[str] = []
        for data, _span in cls._iter_json_objects_with_spans(message):
            tipo = str(data.get("type") or "").lower()
            if tipo not in {"query", "action", "text"}:
                continue
            humano = str(data.get("message") or data.get("respuesta") or "").strip()
            if humano and humano not in textos:
                textos.append(humano)
        return textos[0] if textos else ""

    @classmethod
    def _mensaje_resumen_consulta_sql(cls, resultados: Dict[str, Any]) -> str:
        fallback = IaMicroserviceClient._fallback_query_result(resultados=resultados)
        return str(fallback.get("message") or _MENSAJE_RESPUESTA_IA_NO_LEGIBLE)

    @classmethod
    def procesar_mensaje(
        cls,
        user: AbstractUser,
        conversacion_id: int,
        *,
        pregunta: str,
        confirmar_sql: bool = False,
        sql_propuesto: str = "",
        confirmar_accion: bool = False,
        accion_propuesta: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        IaAccessService.assert_puede_usar_agente(user)
        IaQuotaService.assert_cupo_disponible(user)

        conversacion = IaSessionService.obtener_conversacion(user, conversacion_id)
        pregunta_limpia = (pregunta or "").strip()
        accion_propuesta = accion_propuesta or {}
        if (
            not pregunta_limpia
            and not (confirmar_sql and sql_propuesto)
            and not (confirmar_accion and accion_propuesta)
        ):
            raise IaPreguntaVaciaError()

        with transaction.atomic(using=resolve_tenant_db_alias(user)):
            if pregunta_limpia:
                IaMensaje.objects.create(
                    conversacion=conversacion,
                    rol=IaRolMensaje.USER,
                    contenido=pregunta_limpia,
                )

            contexto_negocio = cls._contexto_negocio_para_microservicio()
            historial = IaSessionService.historial_para_microservicio(conversacion)

            if confirmar_sql and sql_propuesto:
                cls._assert_sql_confirmation_matches_last_proposal(
                    conversacion=conversacion,
                    sql=sql_propuesto,
                )
                return cls._ejecutar_query_confirmada(
                    user=user,
                    conversacion=conversacion,
                    pregunta=pregunta_limpia or "Confirmación de consulta SQL",
                    sql=sql_propuesto,
                    contexto_negocio=contexto_negocio,
                    historial=historial,
                )

            if confirmar_accion and accion_propuesta:
                try:
                    cls._assert_accion_confirmation_matches_last_proposal(
                        conversacion=conversacion,
                        accion_propuesta=accion_propuesta,
                    )
                except IaConfirmacionAccionInvalidaError:
                    if cls._accion_ya_fue_confirmada(
                        conversacion=conversacion,
                        accion_propuesta=accion_propuesta,
                    ):
                        return cls._respuesta_accion_ya_procesada(
                            user=user,
                            conversacion=conversacion,
                            accion_propuesta=accion_propuesta,
                        )
                    raise
                return cls._ejecutar_accion_confirmada(
                    user=user,
                    conversacion=conversacion,
                    pregunta=pregunta_limpia or "Confirmación de creación de documento",
                    accion_propuesta=accion_propuesta,
                    contexto_negocio=contexto_negocio,
                    historial=historial,
                )

            respuesta = IaMicroserviceClient.interpret(
                pregunta=pregunta_limpia,
                session_id=conversacion.id,
                empresa_id=getattr(user, "empresa_id", None),
                contexto_negocio=contexto_negocio,
                modulo_activo=conversacion.modulo_activo,
                historial=historial,
                depth=0,
            )
            return cls._resolver_respuesta_microservicio(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta_limpia,
                respuesta=respuesta,
                contexto_negocio=contexto_negocio,
                historial=historial,
                depth=0,
            )

    @classmethod
    def _resolver_respuesta_microservicio(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        respuesta: Dict[str, Any],
        contexto_negocio: str,
        historial: list[dict[str, str]],
        depth: int,
    ) -> Dict[str, Any]:
        if depth > MAX_AGENT_DEPTH:
            raise IaContratoMicroservicioError(
                motivo="demasiadas rondas de resolución en una sola consulta"
            )

        response_type = str(respuesta.get("type") or "").lower()
        if response_type == "text":
            message = str(respuesta.get("message") or "")
            embebida = cls._extraer_respuesta_microservicio_embebida(message)
            if embebida:
                tipo_embebido = str(embebida.get("type") or "").lower()
                if tipo_embebido == "query":
                    return cls._flujo_query(
                        user=user,
                        conversacion=conversacion,
                        pregunta=pregunta,
                        respuesta=embebida,
                        contexto_negocio=contexto_negocio,
                        historial=historial,
                        depth=depth,
                    )
                if tipo_embebido == "action":
                    return cls._flujo_action(
                        user=user,
                        conversacion=conversacion,
                        pregunta=pregunta,
                        respuesta=embebida,
                        contexto_negocio=contexto_negocio,
                        historial=historial,
                        depth=depth,
                    )
            return cls._flujo_texto(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                respuesta=respuesta,
                action_type=cls._infer_action_type(respuesta),
            )
        if response_type == "query":
            return cls._flujo_query(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                respuesta=respuesta,
                contexto_negocio=contexto_negocio,
                historial=historial,
                depth=depth,
            )
        if response_type == "action":
            return cls._flujo_action(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                respuesta=respuesta,
                contexto_negocio=contexto_negocio,
                historial=historial,
                depth=depth,
            )
        raise IaContratoMicroservicioError(
            motivo=f"type no soportado por el ERP: {response_type}"
        )

    @classmethod
    def _flujo_query(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        respuesta: Dict[str, Any],
        contexto_negocio: str,
        historial: list[dict[str, str]],
        depth: int,
    ) -> Dict[str, Any]:
        sql = (respuesta.get("sql") or "").strip()
        requires_user_confirmation = bool(
            getattr(settings, "IA_SQL_REQUIRES_USER_CONFIRMATION", False)
        ) and bool(respuesta.get("requires_confirmation", True))

        try:
            IaSqlSafetyService.validate(sql)
        except IaSqlNoSeguraError as exc:
            mensaje = (
                "No pude preparar la consulta interna. "
                "Intenta reformular tu solicitud o repítela en unos segundos."
            )
            metadata = {
                "type": "query",
                "error": True,
                "sql_propuesto": sql,
                "counts_for_quota": True,
                "error_tecnico": mensaje_desde_exc(exc)[:2000],
            }
            cls._registrar_auditoria(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                action_type=IaActionType.SQL,
                sql_ejecutado=sql,
                resultado_resumen=mensaje[:2000],
                metadata=json_safe_value(metadata),
            )
            return cls._guardar_respuesta_asistente(
                user=user,
                conversacion=conversacion,
                contenido=mensaje,
                metadata=json_safe_value(metadata),
            )

        if requires_user_confirmation and not respuesta.get("confirmed"):
            mensaje = (
                respuesta.get("message")
                or "Propongo ejecutar la siguiente consulta. ¿Desea confirmar?"
            )
            return cls._guardar_respuesta_asistente(
                user=user,
                conversacion=conversacion,
                contenido=mensaje,
                metadata={
                    "type": "query",
                    "sql_propuesto": sql,
                    "requires_confirmation": True,
                },
            )

        return cls._ejecutar_query_confirmada(
            user=user,
            conversacion=conversacion,
            pregunta=pregunta,
            sql=sql,
            contexto_negocio=contexto_negocio,
            historial=historial,
            depth=depth + 1,
        )

    @classmethod
    def _ejecutar_query_confirmada(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        sql: str,
        contexto_negocio: str,
        historial: list[dict[str, str]],
        depth: int = 1,
    ) -> Dict[str, Any]:
        try:
            resultados = IaReadonlyQueryService.execute(user, sql)
            resultados = cls._colapsar_resultados_tipo_identificacion_tercero(
                pregunta=pregunta,
                historial=historial,
                sql=sql,
                resultados=resultados,
            )
            resultados = cls._enriquecer_resultados_resolucion_local(
                pregunta, resultados
            )
            respuesta = IaMicroserviceClient.continue_after_query(
                pregunta=pregunta,
                session_id=conversacion.id,
                empresa_id=getattr(user, "empresa_id", None),
                contexto_negocio=contexto_negocio,
                modulo_activo=conversacion.modulo_activo,
                historial=historial,
                resultados=resultados,
                depth=depth,
            )

            if str(respuesta.get("type") or "").lower() == "text":
                metadata = {
                    "type": "query",
                    "counts_for_quota": True,
                    "requires_confirmation": False,
                    "query_result": {
                        "sql_ejecutado": resultados["sql"],
                        "columnas": resultados["columnas"],
                        "filas": resultados["filas"][:20],
                        "total_filas": resultados["total_filas"],
                    },
                    "microservice_response": {
                        k: v for k, v in respuesta.items() if k != "message"
                    },
                }
                resumen = cls._sanitizar_mensaje_usuario(
                    str(respuesta.get("message") or "")
                )
                if cls._message_es_json_query_embebido(resumen):
                    resumen = cls._mensaje_resumen_consulta_sql(resultados)
                cls._registrar_auditoria(
                    user=user,
                    conversacion=conversacion,
                    pregunta=pregunta,
                    action_type=IaActionType.SQL,
                    sql_ejecutado=resultados["sql"],
                    filas_devueltas=resultados["total_filas"],
                    resultado_resumen=resumen[:2000],
                    metadata=json_safe_value(metadata),
                )
                return cls._guardar_respuesta_asistente(
                    user=user,
                    conversacion=conversacion,
                    contenido=resumen,
                    metadata=json_safe_value(metadata),
                )

            cls._registrar_auditoria(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                action_type=IaActionType.SQL,
                sql_ejecutado=resultados["sql"],
                filas_devueltas=resultados["total_filas"],
                metadata={
                    "type": "query",
                    "counts_for_quota": True,
                    "requires_confirmation": False,
                    "query_result": {
                        "sql_ejecutado": resultados["sql"],
                        "total_filas": resultados["total_filas"],
                    },
                    "respuesta_siguiente": respuesta,
                },
            )
            return cls._resolver_respuesta_microservicio(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                respuesta=respuesta,
                contexto_negocio=contexto_negocio,
                historial=historial,
                depth=depth,
            )
        except ProgrammingError as exc:
            mensaje = mensaje_error_sql_esquema(exc, pregunta=pregunta, sql=sql)
            metadata = {
                "type": "query",
                "error": True,
                "sql_ejecutado": sql,
                "counts_for_quota": True,
                "error_tecnico": detalle_tecnico_sql(exc),
            }
            cls._registrar_auditoria(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                action_type=IaActionType.SQL,
                sql_ejecutado=sql,
                resultado_resumen=mensaje[:2000],
                metadata=json_safe_value(metadata),
            )
            return cls._guardar_respuesta_asistente(
                user=user,
                conversacion=conversacion,
                contenido=mensaje,
                metadata=json_safe_value(metadata),
            )
        except Exception as exc:
            cls._registrar_auditoria(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                action_type=IaActionType.SQL,
                sql_ejecutado=sql,
                error_message=str(exc),
                metadata={"type": "query"},
            )
            raise

    @staticmethod
    def _assert_sql_confirmation_matches_last_proposal(
        *,
        conversacion: IaConversacion,
        sql: str,
    ) -> None:
        latest_assistant_message = (
            conversacion.mensajes.filter(rol=IaRolMensaje.ASSISTANT)
            .order_by("-created_at", "-id")
            .first()
        )
        if latest_assistant_message is None:
            raise IaConfirmacionSqlInvalidaError(
                motivo="no existe una propuesta SQL previa en la conversación"
            )

        metadata = latest_assistant_message.metadata or {}
        expected_sql = str(metadata.get("sql_propuesto") or "").strip()
        is_pending_query = (
            metadata.get("type") == "query"
            and bool(metadata.get("requires_confirmation"))
            and bool(expected_sql)
        )
        if not is_pending_query:
            raise IaConfirmacionSqlInvalidaError(
                motivo="la última respuesta del asistente no es una consulta pendiente por confirmar"
            )

        if expected_sql != (sql or "").strip():
            raise IaConfirmacionSqlInvalidaError(
                motivo="el SQL enviado no coincide con la última consulta propuesta por el asistente"
            )

    @classmethod
    def _flujo_action(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        respuesta: Dict[str, Any],
        contexto_negocio: str,
        historial: list[dict[str, str]],
        depth: int,
    ) -> Dict[str, Any]:
        action_name = str(respuesta.get("action_name") or "").strip()
        action_params = dict(respuesta.get("params") or {})
        if action_name == "dashboard_summary":
            action_params.setdefault("modulo_activo", conversacion.modulo_activo)

        try:
            resolution = IaActionService.resolve(
                user=user,
                action_name=action_name,
                params=action_params,
                erp_confirmed=False,
            )
        except Exception as exc:
            from ewoa.ia.errors import (
                IaAccionNoEjecutableError,
                IaAccionNoRegistradaError,
            )

            if isinstance(exc, (IaAccionNoEjecutableError, IaAccionNoRegistradaError)):
                mensaje = mensaje_desde_exc(exc)
                if action_name == "crear_tercero":
                    mensaje = cls._mensaje_chat_crear_tercero(
                        mensaje,
                        pregunta=pregunta,
                        conversacion=conversacion,
                    )
                metadata = {
                    "type": "action",
                    "action_name": action_name,
                    "category": "documento",
                    "error": True,
                    "retryable": True,
                    "counts_for_quota": False,
                    "accion_propuesta": {
                        "action_name": action_name,
                        "params": action_params,
                    },
                }
                cls._registrar_auditoria(
                    user=user,
                    conversacion=conversacion,
                    pregunta=pregunta,
                    action_type=IaActionType.CHAT,
                    metadata=json_safe_value(metadata),
                    resultado_resumen=mensaje[:2000],
                    error_message=mensaje[:2000],
                )
                return cls._guardar_respuesta_asistente(
                    user=user,
                    conversacion=conversacion,
                    contenido=mensaje,
                    metadata=json_safe_value(metadata),
                )
            raise

        metadata = cls._build_action_metadata(resolution)
        audit_metadata = cls._build_action_audit_metadata(resolution)
        action_type = cls._infer_action_type_from_resolution(resolution)
        if resolution.missing_params:
            mensaje = cls._build_missing_params_user_message(
                resolution,
                microservice_message=str(respuesta.get("message") or "").strip()
                or None,
            )
            if action_name == "crear_tercero":
                mensaje = cls._mensaje_chat_crear_tercero(
                    mensaje,
                    pregunta=pregunta,
                    conversacion=conversacion,
                )
            cls._registrar_auditoria(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                action_type=action_type,
                metadata=audit_metadata,
                resultado_resumen=mensaje[:2000],
            )
            return cls._guardar_respuesta_asistente(
                user=user,
                conversacion=conversacion,
                contenido=mensaje,
                metadata=json_safe_value(metadata),
            )

        result = resolution.result or {}
        if resolution.executed and result.get("status") == "pending_confirmation":
            mensaje = (
                str(respuesta.get("message") or "").strip()
                or result.get("message")
                or "Revise el resumen y confirme para crear el documento."
            )
            metadata.update(
                {
                    "requires_confirmation": True,
                    "status": "pending_confirmation",
                    "counts_for_quota": False,
                    "resumen": result.get("resumen"),
                    "accion_propuesta": result.get("accion_propuesta")
                    or {
                        "action_name": resolution.action_name,
                        "params": resolution.provided_params,
                    },
                }
            )
            audit_metadata["requires_confirmation"] = True
            audit_metadata["status"] = "pending_confirmation"
            audit_metadata["counts_for_quota"] = False
            cls._registrar_auditoria(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                action_type=IaActionType.CHAT,
                metadata=audit_metadata,
                resultado_resumen=mensaje[:2000],
            )
            return cls._guardar_respuesta_asistente(
                user=user,
                conversacion=conversacion,
                contenido=mensaje,
                metadata=json_safe_value(metadata),
            )

        if resolution.continue_with_microservice and resolution.result is not None:
            return cls._continuar_accion_con_microservicio(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                contexto_negocio=contexto_negocio,
                historial=historial,
                resolution=resolution,
                depth=depth + 1,
            )

        mensaje = (
            respuesta.get("message")
            or resolution.result_message
            or f"Acción '{action_name}' ejecutada correctamente."
        )
        if result.get("status") == "created":
            metadata["documento"] = {
                "documento_id": result.get("documento_id"),
                "numero_documento": result.get("numero_documento"),
                "total": result.get("total"),
                "estado_pago": result.get("estado_pago"),
            }
            metadata["resumen"] = result.get("resumen")
            cls._adjuntar_pdf_documento_creado(
                metadata,
                user=user,
                documento_id=result.get("documento_id"),
            )
        cls._registrar_auditoria(
            user=user,
            conversacion=conversacion,
            pregunta=pregunta,
            action_type=action_type,
            metadata=audit_metadata,
            resultado_resumen=mensaje[:2000],
        )
        return cls._guardar_respuesta_asistente(
            user=user,
            conversacion=conversacion,
            contenido=mensaje,
            metadata=json_safe_value(metadata),
        )

    @classmethod
    def _ejecutar_accion_confirmada(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        accion_propuesta: Dict[str, Any],
        contexto_negocio: str,
        historial: list[dict[str, str]],
    ) -> Dict[str, Any]:
        del contexto_negocio, historial
        action_name = str(accion_propuesta.get("action_name") or "").strip()
        params = dict(accion_propuesta.get("params") or {})
        try:
            resolution = IaActionService.resolve(
                user=user,
                action_name=action_name,
                params=params,
                erp_confirmed=True,
            )
        except Exception as exc:
            from ewoa.ia.errors import IaAccionNoEjecutableError

            if isinstance(exc, IaAccionNoEjecutableError):
                mensaje = mensaje_desde_exc(exc)
                metadata = {
                    "type": "action",
                    "action_name": action_name,
                    "category": "documento",
                    "error": True,
                    "retryable": True,
                    "counts_for_quota": False,
                    "accion_propuesta": accion_propuesta,
                }
                cls._registrar_auditoria(
                    user=user,
                    conversacion=conversacion,
                    pregunta=pregunta,
                    action_type=IaActionType.CHAT,
                    metadata=json_safe_value(metadata),
                    resultado_resumen=mensaje[:2000],
                    error_message=mensaje[:2000],
                )
                return cls._guardar_respuesta_asistente(
                    user=user,
                    conversacion=conversacion,
                    contenido=mensaje,
                    metadata=json_safe_value(metadata),
                )
            raise

        result = resolution.result or {}
        if result.get("status") != "created":
            # Errores de validación al confirmar: devolver al chat para reintentar
            if result.get("status") == "pending_confirmation":
                raise IaConfirmacionAccionInvalidaError(
                    motivo="la acción sigue pendiente; no se aplicó confirmado=true"
                )
            raise IaConfirmacionAccionInvalidaError(
                motivo=(
                    result.get("message") or "la acción confirmada no creó el registro"
                )
            )

        mensaje = (
            resolution.result_message
            or result.get("message")
            or "Creado correctamente."
        )
        metadata = cls._build_action_metadata(resolution)
        metadata["requires_confirmation"] = False
        metadata["counts_for_quota"] = True
        if result.get("documento_id") or result.get("numero_documento"):
            metadata["documento"] = {
                "documento_id": result.get("documento_id"),
                "numero_documento": result.get("numero_documento"),
                "total": result.get("total"),
                "estado_pago": result.get("estado_pago"),
            }
            cls._adjuntar_pdf_documento_creado(
                metadata,
                user=user,
                documento_id=result.get("documento_id"),
            )
        if result.get("entidad"):
            metadata["entidad"] = {
                "tipo": result.get("entidad"),
                "id": result.get("entidad_id") or result.get("documento_id"),
            }
        metadata["resumen"] = result.get("resumen")
        audit_meta = cls._build_action_audit_metadata(resolution)
        audit_meta["counts_for_quota"] = True
        audit_meta["requires_confirmation"] = False
        cls._registrar_auditoria(
            user=user,
            conversacion=conversacion,
            pregunta=pregunta,
            action_type=cls._infer_action_type_from_resolution(resolution),
            metadata=audit_meta,
            resultado_resumen=mensaje[:2000],
        )
        cls._marcar_accion_confirmada(
            conversacion=conversacion,
            accion_propuesta=accion_propuesta,
        )
        return cls._guardar_respuesta_asistente(
            user=user,
            conversacion=conversacion,
            contenido=mensaje,
            metadata=json_safe_value(metadata),
        )

    _ACCION_ENTIDAD_LABELS: dict[str, str] = {
        "crear_tercero": "tercero",
        "crear_producto": "producto",
        "crear_factura_venta": "factura de venta",
        "crear_factura_compra": "factura de compra",
    }

    @staticmethod
    def _mismo_action_name(
        expected: Dict[str, Any],
        proposed: Dict[str, Any],
    ) -> bool:
        expected_name = str(expected.get("action_name") or "").strip()
        proposed_name = str(proposed.get("action_name") or "").strip()
        return bool(expected_name) and expected_name == proposed_name

    @classmethod
    def _acciones_coinciden(
        cls,
        expected: Dict[str, Any],
        proposed: Dict[str, Any],
    ) -> bool:
        return cls._mismo_action_name(expected, proposed)

    @classmethod
    def _accion_ya_fue_confirmada(
        cls,
        *,
        conversacion: IaConversacion,
        accion_propuesta: Dict[str, Any],
    ) -> bool:
        for msg in conversacion.mensajes.filter(rol=IaRolMensaje.ASSISTANT).order_by(
            "-created_at", "-id"
        ):
            metadata = msg.metadata or {}
            if metadata.get("confirmation_status") != "confirmed":
                continue
            expected = metadata.get("accion_propuesta") or {}
            if cls._acciones_coinciden(expected, accion_propuesta):
                return True
        return False

    @classmethod
    def _marcar_accion_confirmada(
        cls,
        *,
        conversacion: IaConversacion,
        accion_propuesta: Dict[str, Any],
    ) -> None:
        for msg in conversacion.mensajes.filter(rol=IaRolMensaje.ASSISTANT).order_by(
            "-created_at", "-id"
        ):
            metadata = dict(msg.metadata or {})
            if metadata.get("type") != "action":
                continue
            if not metadata.get("requires_confirmation"):
                continue
            expected = metadata.get("accion_propuesta") or {}
            if not cls._acciones_coinciden(expected, accion_propuesta):
                continue
            metadata["requires_confirmation"] = False
            metadata["confirmation_status"] = "confirmed"
            msg.metadata = metadata
            msg.save(update_fields=["metadata"])
            return

    @classmethod
    def _respuesta_accion_ya_procesada(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        accion_propuesta: Dict[str, Any],
    ) -> Dict[str, Any]:
        action_name = str(accion_propuesta.get("action_name") or "").strip()
        entidad = cls._ACCION_ENTIDAD_LABELS.get(action_name, "registro")
        return cls._guardar_respuesta_asistente(
            user=user,
            conversacion=conversacion,
            contenido=(
                f"Listo, esta acción ya está confirmada. "
                f"El {entidad} correspondiente ya quedó procesado."
            ),
            metadata={
                "type": "text",
                "counts_for_quota": False,
                "already_confirmed": True,
            },
        )

    @staticmethod
    def _assert_accion_confirmation_matches_last_proposal(
        *,
        conversacion: IaConversacion,
        accion_propuesta: Dict[str, Any],
    ) -> None:
        latest_assistant_message = (
            conversacion.mensajes.filter(rol=IaRolMensaje.ASSISTANT)
            .order_by("-created_at", "-id")
            .first()
        )
        if latest_assistant_message is None:
            raise IaConfirmacionAccionInvalidaError(
                motivo="no existe una propuesta de acción previa en la conversación"
            )

        metadata = latest_assistant_message.metadata or {}
        expected = metadata.get("accion_propuesta") or {}
        is_pending = (
            metadata.get("type") == "action"
            and bool(metadata.get("requires_confirmation"))
            and bool(expected.get("action_name"))
        )
        if not is_pending:
            raise IaConfirmacionAccionInvalidaError(
                motivo="la última respuesta del asistente no es una acción pendiente por confirmar"
            )

        expected_name = str(expected.get("action_name") or "").strip()
        proposed_name = str(accion_propuesta.get("action_name") or "").strip()
        if expected_name != proposed_name:
            raise IaConfirmacionAccionInvalidaError(
                motivo="la acción enviada no coincide con la última propuesta del asistente"
            )

    @classmethod
    def _continuar_accion_con_microservicio(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        contexto_negocio: str,
        historial: list[dict[str, str]],
        resolution: IaActionResolution,
        depth: int,
    ) -> Dict[str, Any]:
        respuesta = IaMicroserviceClient.continue_after_action(
            pregunta=pregunta,
            session_id=conversacion.id,
            empresa_id=getattr(user, "empresa_id", None),
            contexto_negocio=contexto_negocio,
            modulo_activo=conversacion.modulo_activo,
            historial=historial,
            action_name=resolution.action_name,
            params=resolution.provided_params,
            result=resolution.result or {},
            depth=depth,
        )
        metadata = cls._build_action_metadata(resolution)
        audit_metadata = cls._build_action_audit_metadata(resolution)
        audit_metadata["microservice_response"] = {
            key: value for key, value in respuesta.items() if key != "message"
        }

        if str(respuesta.get("type") or "").lower() == "text":
            raw_message = str(respuesta.get("message") or "")
            if cls._message_es_respuesta_tecnica_embebida(raw_message):
                mensaje = (
                    cls._mensaje_humano_de_respuesta_embebida(raw_message)
                    or resolution.result_message
                    or f"Acción '{resolution.action_name}' ejecutada correctamente."
                )
            else:
                mensaje = (
                    raw_message
                    or resolution.result_message
                    or f"Acción '{resolution.action_name}' ejecutada correctamente."
                )
            cls._registrar_auditoria(
                user=user,
                conversacion=conversacion,
                pregunta=pregunta,
                action_type=cls._infer_action_type_from_resolution(resolution),
                metadata=audit_metadata,
                resultado_resumen=mensaje[:2000],
            )
            return cls._guardar_respuesta_asistente(
                user=user,
                conversacion=conversacion,
                contenido=mensaje,
                metadata=json_safe_value(metadata),
            )

        cls._registrar_auditoria(
            user=user,
            conversacion=conversacion,
            pregunta=pregunta,
            action_type=cls._infer_action_type_from_resolution(resolution),
            metadata={**audit_metadata, "respuesta_siguiente": respuesta},
            resultado_resumen=str(resolution.result_message or "")[:2000],
        )
        return cls._resolver_respuesta_microservicio(
            user=user,
            conversacion=conversacion,
            pregunta=pregunta,
            respuesta=respuesta,
            contexto_negocio=contexto_negocio,
            historial=historial,
            depth=depth,
        )

    @classmethod
    def _flujo_texto(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        respuesta: Dict[str, Any],
        action_type: str,
    ) -> Dict[str, Any]:
        mensaje = respuesta.get("message") or "¿En qué más puedo ayudarte?"
        mensaje_str = str(mensaje)
        if cls._message_es_respuesta_tecnica_embebida(mensaje_str):
            mensaje = (
                cls._mensaje_humano_de_respuesta_embebida(mensaje_str)
                or _MENSAJE_RESPUESTA_IA_NO_LEGIBLE
            )
        else:
            mensaje = cls._sanitizar_mensaje_usuario(mensaje_str)
        mensaje = cls._mensaje_chat_crear_tercero(
            str(mensaje),
            pregunta=pregunta,
            conversacion=conversacion,
        )
        metadata = {
            "type": "text",
            "counts_for_quota": True,
            **{k: v for k, v in respuesta.items() if k != "message"},
        }
        cls._registrar_auditoria(
            user=user,
            conversacion=conversacion,
            pregunta=pregunta,
            action_type=IaActionType.CHAT,
            resultado_resumen=mensaje[:2000],
            metadata=json_safe_value(metadata),
        )
        return cls._guardar_respuesta_asistente(
            user=user,
            conversacion=conversacion,
            contenido=mensaje,
            metadata=json_safe_value(metadata),
        )

    @classmethod
    def _guardar_respuesta_asistente(
        cls,
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        contenido: str,
        metadata: Dict[str, Any],
    ) -> Dict[str, Any]:
        metadata_segura = json_safe_value(metadata)
        mensaje = IaMensaje.objects.create(
            conversacion=conversacion,
            rol=IaRolMensaje.ASSISTANT,
            contenido=contenido,
            metadata=metadata_segura,
        )
        conversacion.updated_at = timezone.now()
        conversacion.save(update_fields=["updated_at"])

        cupo = IaQuotaService.obtener_estado(user=user)
        return {
            "message": "Respuesta generada",
            "data": {
                "mensaje": IaMensajeSerializer_data(mensaje),
                "cupo": {
                    "consumo_periodo": cupo.consumo_periodo,
                    "limite_mensual": cupo.limite_mensual,
                    "disponibles": cupo.disponibles,
                    "bloqueado": cupo.bloqueado,
                },
            },
        }

    @staticmethod
    def _build_missing_params_user_message(
        resolution: IaActionResolution,
        *,
        microservice_message: str | None = None,
    ) -> str:
        if microservice_message:
            return microservice_message

        titulo = (resolution.description or "el informe").strip().rstrip(".")
        etiquetas = [
            _ACTION_PARAM_LABELS.get(param, param.replace("_", " "))
            for param in resolution.missing_params
        ]
        if len(etiquetas) == 1:
            lista = etiquetas[0]
        elif len(etiquetas) == 2:
            lista = f"{etiquetas[0]} y {etiquetas[1]}"
        else:
            lista = ", ".join(etiquetas[:-1]) + f" y {etiquetas[-1]}"

        if resolution.category == "documento":
            return f"Para crear {titulo}, indícame por favor: {lista}."
        return f"Para generar {titulo}, indícame por favor: {lista}."

    @staticmethod
    def _canonical_json(value: Any) -> str:
        """
        Normaliza tipos (1 vs '1') para comparar propuestas de confirmación.
        """

        def _norm(obj: Any) -> Any:
            if isinstance(obj, dict):
                return {
                    str(k): _norm(v)
                    for k, v in sorted(obj.items(), key=lambda x: str(x[0]))
                }
            if isinstance(obj, (list, tuple)):
                return [_norm(v) for v in obj]
            if isinstance(obj, bool):
                return obj
            if isinstance(obj, (int, float)):
                return obj
            if obj is None:
                return None
            text = str(obj).strip()
            if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
                try:
                    return int(text)
                except ValueError:
                    return text
            return text

        return json.dumps(_norm(value), sort_keys=True, ensure_ascii=False)

    @staticmethod
    def _infer_action_type(respuesta: Dict[str, Any]) -> str:
        intent = str(respuesta.get("intent") or "").lower()
        if intent == "dashboard":
            return IaActionType.DASHBOARD
        if intent == "clarify":
            return IaActionType.CLARIFY
        return IaActionType.CHAT

    @staticmethod
    def _build_action_metadata(resolution: IaActionResolution) -> Dict[str, Any]:
        metadata = {
            "type": "action",
            "action_name": resolution.action_name,
            "category": resolution.category,
        }
        if resolution.missing_params:
            metadata["missing_params"] = resolution.missing_params
        report_delivery = IaChatOrchestratorService._build_report_delivery_metadata(
            resolution
        )
        if report_delivery:
            metadata["report_delivery"] = report_delivery
        return metadata

    @staticmethod
    def _build_action_audit_metadata(resolution: IaActionResolution) -> Dict[str, Any]:
        result = resolution.result or {}
        status = result.get("status")
        metadata = {
            "type": "action",
            "action_name": resolution.action_name,
            "description": resolution.description,
            "endpoint": resolution.endpoint,
            "method": resolution.method,
            "handler": resolution.handler,
            "category": resolution.category,
            "continue_with_microservice": resolution.continue_with_microservice,
            "required_params": resolution.required_params,
            "optional_params": resolution.optional_params,
            "missing_params": resolution.missing_params,
            "executed": resolution.executed,
            "status": status,
            # Sin payload PII completo (NIT, nombres, precios…).
            "provided_param_keys": sorted(resolution.provided_params.keys()),
            "result_keys": sorted(result.keys()) if isinstance(result, dict) else [],
            "counts_for_quota": status == "created"
            or (
                resolution.category != "documento"
                and resolution.executed
                and status not in ("pending_confirmation",)
            ),
        }
        if isinstance(result, dict):
            for key in (
                "documento_id",
                "entidad_id",
                "entidad",
                "numero_documento",
                "estado_pago",
            ):
                if key in result:
                    metadata[key] = result.get(key)
        report_delivery = IaChatOrchestratorService._build_report_delivery_metadata(
            resolution
        )
        if report_delivery:
            metadata["report_delivery"] = report_delivery
        return metadata

    @staticmethod
    def _adjuntar_pdf_documento_creado(
        metadata: Dict[str, Any],
        *,
        user: AbstractUser,
        documento_id: int | None,
    ) -> None:
        if not documento_id:
            return
        try:
            from ewoa.ia.services.pdf_enlace_service import (
                metadata_entrega_chat,
                publicar_pdf_documento_inventario,
            )

            entrega = publicar_pdf_documento_inventario(
                user=user, documento_id=int(documento_id)
            )
            metadata["report_delivery"] = metadata_entrega_chat(entrega)
        except Exception:
            pass

    @staticmethod
    def _build_report_delivery_metadata(
        resolution: IaActionResolution,
    ) -> Dict[str, Any] | None:
        result = resolution.result or {}
        if resolution.category != "report" or not result.get("file_response"):
            return None
        if result.get("url_descarga"):
            return {
                "mode": "public_link",
                "method": "GET",
                "endpoint": result.get("url_path") or result.get("url_descarga"),
                "url_descarga": result.get("url_descarga"),
                "url_path": result.get("url_path"),
                "params": {},
                "filename": result.get("filename"),
                "content_type": result.get("content_type"),
                "status": result.get("report_status") or "generated",
            }
        return {
            "mode": "frontend_download",
            "method": resolution.method,
            "endpoint": resolution.endpoint,
            "params": resolution.provided_params,
            "filename": result.get("filename"),
            "content_type": result.get("content_type"),
            "status": result.get("report_status") or "generated",
        }

    @staticmethod
    def _infer_action_type_from_resolution(resolution: IaActionResolution) -> str:
        if resolution.category == "dashboard":
            return IaActionType.DASHBOARD
        if resolution.category == "documento":
            return IaActionType.DOCUMENTO
        return IaActionType.REPORT

    @staticmethod
    def _registrar_auditoria(
        *,
        user: AbstractUser,
        conversacion: IaConversacion,
        pregunta: str,
        action_type: str,
        sql_ejecutado: str = "",
        filas_devueltas: int | None = None,
        resultado_resumen: str = "",
        error_message: str = "",
        metadata: Dict[str, Any] | None = None,
    ) -> None:
        db_alias = resolve_ia_db_alias(user)
        IaConsultaAuditoria.objects.using(db_alias).create(
            usuario=user,
            conversacion=conversacion,
            canal=IaCanal.ERP,
            action_type=action_type,
            pregunta=pregunta[:4000],
            sql_ejecutado=sql_ejecutado[:8000],
            filas_devueltas=filas_devueltas,
            resultado_resumen=(resultado_resumen or "")[:4000],
            error_message=(error_message or "")[:2000],
            metadata=json_safe_value(metadata or {}),
        )


def IaMensajeSerializer_data(mensaje: IaMensaje) -> Dict[str, Any]:
    return {
        "id": mensaje.id,
        "rol": mensaje.rol,
        "contenido": mensaje.contenido,
        "metadata": mensaje.metadata,
        "created_at": mensaje.created_at.isoformat() if mensaje.created_at else None,
    }
