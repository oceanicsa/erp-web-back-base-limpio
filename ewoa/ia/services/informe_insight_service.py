"""Análisis IA sobre informes generados + historial de insights."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from ewoa.core.tenant_transaction import resolve_ia_db_alias
from ewoa.ia.errors.errores_ia import (
    IaInformeAnalisisInvalidoError,
    MENSAJE_ANALISIS_SIN_DATOS,
)
from ewoa.ia.models.auditoria import IaActionType, IaCanal, IaConsultaAuditoria
from ewoa.ia.models.informe_insight import IaInformeInsight
from ewoa.ia.services.access_service import IaAccessService
from ewoa.ia.services.ia_microservice_client import IaMicroserviceClient
from ewoa.ia.services.informe_ia_directrices import aplicar_directrices_a_datos
from ewoa.ia.services.informe_ia_quota_service import InformeIaQuotaService
from ewoa.ia.services.informe_ia_resolver import (
    InformeIaDatosResolver,
    datos_requieren_resolucion,
)
from ewoa.ia.services.readonly_query_service import json_safe_value

INSIGHT_HISTORIAL_MAX = 10
_MAX_FILAS_ENVIO = 150
_MAX_CELDA_CHARS = 500
_MAX_DATOS_BYTES = 400_000


class IaInformeInsightService:
    @classmethod
    def listar_historial(
        cls,
        *,
        user: AbstractUser,
        informe_codigo: str | None = None,
    ) -> List[IaInformeInsight]:
        db_alias = resolve_ia_db_alias(user)
        qs = (
            IaInformeInsight.objects.using(db_alias)
            .filter(usuario=user)
            .order_by("-created_at", "-id")
        )
        codigo = (informe_codigo or "").strip()
        if codigo:
            qs = qs.filter(informe_codigo=codigo)
        return list(qs[:INSIGHT_HISTORIAL_MAX])

    @classmethod
    def generar_analisis(
        cls,
        *,
        user: AbstractUser,
        informe_codigo: str,
        informe_titulo: str,
        modulo_activo: str,
        filtros: Dict[str, Any] | None,
        datos: Dict[str, Any] | None,
        filtros_resumen: str = "",
        request=None,
    ) -> Dict[str, Any]:
        IaAccessService.assert_puede_usar_agente(user)

        codigo = (informe_codigo or "").strip()
        titulo = (informe_titulo or "").strip()
        if not codigo:
            raise IaInformeAnalisisInvalidoError(
                motivo="falta informe_codigo",
                field="informe_codigo",
            )
        if not titulo:
            raise IaInformeAnalisisInvalidoError(
                motivo="falta informe_titulo",
                field="informe_titulo",
            )

        datos_entrada = dict(datos or {})
        if request is not None and datos_requieren_resolucion(codigo, datos_entrada):
            datos_entrada = InformeIaDatosResolver.resolver(
                request=request,
                user=user,
                informe_codigo=codigo,
                filtros=filtros,
            )

        datos_sanitizados = cls._sanitizar_datos(datos_entrada)
        if not cls._tiene_contenido_analizable(datos_sanitizados):
            raise IaInformeAnalisisInvalidoError(
                motivo="no hay datos del informe para analizar",
                field="datos",
                mensaje_usuario=MENSAJE_ANALISIS_SIN_DATOS,
            )

        empresa_id = getattr(user, "empresa_id", None)
        contexto = IaAccessService.get_contexto_negocio()
        modulo = (modulo_activo or "reportes").strip() or "reportes"

        resumen_filtros = filtros_resumen or cls._resumen_filtros(filtros)

        datos_para_micro, directrices_analisis = aplicar_directrices_a_datos(
            datos_sanitizados,
            informe_codigo=codigo,
            informe_titulo=titulo,
            modulo_activo=modulo,
        )

        reserva = InformeIaQuotaService.reservar_cupo_atomico(
            user,
            informe_codigo=codigo,
            informe_titulo=titulo,
        )
        try:
            analisis = IaMicroserviceClient.analyze_report(
                informe_codigo=codigo,
                informe_titulo=titulo,
                contexto_negocio=contexto,
                empresa_id=empresa_id,
                usuario_id=int(user.pk),
                modulo_activo=modulo,
                filtros=dict(filtros or {}),
                datos=datos_para_micro,
                filtros_resumen=resumen_filtros,
                directrices_analisis=directrices_analisis,
            )
        except Exception:
            InformeIaQuotaService.liberar_reserva(user, reserva)
            raise

        db_alias = resolve_ia_db_alias(user)
        with transaction.atomic(using=db_alias):
            insight = cls._guardar_insight(
                user=user,
                informe_codigo=codigo,
                informe_titulo=titulo,
                filtros_resumen=resumen_filtros,
                analisis=analisis,
                metadata={
                    "modulo_activo": modulo,
                    "filas_enviadas": datos_sanitizados.get("total_filas"),
                    "truncado": bool(datos_sanitizados.get("truncado")),
                },
            )
            cls._completar_reserva_auditoria(
                user=user,
                auditoria=reserva,
                informe_codigo=codigo,
                insight_id=insight.id,
                resumen=analisis.get("resumen_corto") or "",
            )
            cls._recortar_historial(user=user)

        estado_cupo = InformeIaQuotaService.obtener_estado(user=user)
        return {
            "insight": cls.serializar_insight(insight),
            "cupo": cls._serializar_cupo(estado_cupo),
        }

    @staticmethod
    def _serializar_cupo(estado) -> Dict[str, Any]:
        return {
            "limite_mensual": estado.limite_mensual,
            "consumo_periodo": estado.consumo_periodo,
            "disponibles": estado.disponibles,
            "bloqueado": estado.bloqueado,
            "mensaje": estado.mensaje,
            "consumo_periodo_inicio": estado.consumo_periodo_inicio,
            "proxima_renovacion": estado.proxima_renovacion,
            "fuente_limite": estado.fuente_limite,
        }

    @classmethod
    def _tiene_contenido_analizable(cls, datos: Dict[str, Any]) -> bool:
        if (datos.get("texto_resumen") or "").strip():
            return True
        if (datos.get("totales") or {}) != {}:
            return True
        filas = datos.get("filas")
        if isinstance(filas, list) and filas:
            return True
        return False

    @classmethod
    def _sanitizar_datos(cls, datos: Dict[str, Any]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        columnas = datos.get("columnas")
        if isinstance(columnas, list):
            out["columnas"] = [str(c)[:120] for c in columnas[:40]]

        filas_raw = datos.get("filas")
        truncado = False
        filas: list[Any] = []
        if isinstance(filas_raw, list):
            for row in filas_raw[:_MAX_FILAS_ENVIO]:
                if isinstance(row, dict):
                    filas.append(
                        {
                            str(k)[:80]: cls._truncate_cell(v)
                            for k, v in list(row.items())[:40]
                        }
                    )
                elif isinstance(row, (list, tuple)):
                    filas.append([cls._truncate_cell(c) for c in row[:40]])
                else:
                    filas.append(cls._truncate_cell(row))
            if len(filas_raw) > _MAX_FILAS_ENVIO:
                truncado = True

        out["filas"] = filas
        out["total_filas"] = datos.get("total_filas")
        if out["total_filas"] is None and isinstance(filas_raw, list):
            out["total_filas"] = len(filas_raw)

        totales = datos.get("totales")
        if isinstance(totales, dict):
            out["totales"] = {
                str(k)[:80]: cls._truncate_cell(v) for k, v in totales.items()
            }

        texto = datos.get("texto_resumen")
        if texto is not None:
            out["texto_resumen"] = str(texto)[:8000]

        out["truncado"] = truncado or bool(datos.get("truncado"))
        cls._assert_payload_size(out)
        return out

    @staticmethod
    def _truncate_cell(value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (int, float, bool)):
            return value
        text = str(value)
        if len(text) > _MAX_CELDA_CHARS:
            return text[:_MAX_CELDA_CHARS] + "…"
        return text

    @classmethod
    def _assert_payload_size(cls, datos: Dict[str, Any]) -> None:
        encoded = json.dumps(json_safe_value(datos), ensure_ascii=False)
        if len(encoded.encode("utf-8")) > _MAX_DATOS_BYTES:
            raise IaInformeAnalisisInvalidoError(
                motivo="los datos del informe superan el tamaño permitido",
                field="datos",
            )

    @staticmethod
    def _resumen_filtros(filtros: Dict[str, Any] | None) -> str:
        if not filtros:
            return ""
        partes = []
        for key, value in filtros.items():
            if value in (None, "", [], {}):
                continue
            partes.append(f"{key}: {value}")
        texto = "; ".join(partes)
        return texto[:1000]

    @classmethod
    def _guardar_insight(
        cls,
        *,
        user: AbstractUser,
        informe_codigo: str,
        informe_titulo: str,
        filtros_resumen: str,
        analisis: Dict[str, Any],
        metadata: Dict[str, Any],
    ) -> IaInformeInsight:
        db_alias = resolve_ia_db_alias(user)
        return IaInformeInsight.objects.using(db_alias).create(
            usuario=user,
            informe_codigo=informe_codigo[:120],
            informe_titulo=informe_titulo[:255],
            filtros_resumen=(filtros_resumen or "")[:2000],
            retroalimentacion=str(analisis.get("retroalimentacion") or "")[:12000],
            acciones=list(analisis.get("acciones") or [])[:20],
            resumen_corto=str(analisis.get("resumen_corto") or "")[:4000],
            metadata=json_safe_value(metadata),
        )

    @classmethod
    def _recortar_historial(cls, *, user: AbstractUser) -> None:
        db_alias = resolve_ia_db_alias(user)
        qs = (
            IaInformeInsight.objects.using(db_alias)
            .filter(usuario=user)
            .order_by("-created_at", "-id")
        )
        sobrantes = list(
            qs.values_list("id", flat=True)[INSIGHT_HISTORIAL_MAX:]
        )
        if not sobrantes:
            return
        IaInformeInsight.objects.using(db_alias).filter(id__in=sobrantes).delete()

    @classmethod
    def _completar_reserva_auditoria(
        cls,
        *,
        user: AbstractUser,
        auditoria: IaConsultaAuditoria,
        informe_codigo: str,
        insight_id: int,
        resumen: str,
    ) -> None:
        db_alias = resolve_ia_db_alias(user)
        meta = dict(auditoria.metadata or {})
        meta["counts_for_quota"] = True
        meta["informe_codigo"] = informe_codigo
        meta["insight_id"] = insight_id
        auditoria.resultado_resumen = (resumen or "")[:4000]
        auditoria.metadata = json_safe_value(meta)
        auditoria.save(
            using=db_alias,
            update_fields=["resultado_resumen", "metadata"],
        )

    @classmethod
    def _registrar_auditoria_consumo(
        cls,
        *,
        user: AbstractUser,
        informe_codigo: str,
        informe_titulo: str,
        insight_id: int,
        resumen: str,
    ) -> None:
        db_alias = resolve_ia_db_alias(user)
        IaConsultaAuditoria.objects.using(db_alias).create(
            usuario=user,
            conversacion=None,
            canal=IaCanal.ERP,
            action_type=IaActionType.INFORME_ANALISIS,
            pregunta=f"Análisis IA: {informe_titulo}"[:4000],
            resultado_resumen=(resumen or "")[:4000],
            metadata=json_safe_value(
                {
                    "counts_for_quota": True,
                    "informe_codigo": informe_codigo,
                    "insight_id": insight_id,
                }
            ),
        )

    @staticmethod
    def serializar_insight(insight: IaInformeInsight) -> Dict[str, Any]:
        return {
            "id": insight.id,
            "informe_codigo": insight.informe_codigo,
            "informe_titulo": insight.informe_titulo,
            "filtros_resumen": insight.filtros_resumen,
            "retroalimentacion": insight.retroalimentacion,
            "acciones": insight.acciones,
            "resumen_corto": insight.resumen_corto,
            "created_at": (
                insight.created_at.isoformat() if insight.created_at else None
            ),
        }
