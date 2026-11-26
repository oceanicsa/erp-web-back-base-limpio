# -*- coding: utf-8 -*-
"""Orquestador de retenciones automáticas (dispatcher).

Estado actual
-------------
Calcula RF/RI vía reglas Strategy reales (no stubs), escribe cabecera y
detalle ``inm_documento_impuesto``, y deja auditoría en ``LogRetencionAplicada``.

Contrato de cabecera
--------------------
- Escribe ``tot_valor_rete*`` si alguna regla aplicó retención real
  (``reglas_aplicadas > 0``).
- También pone a 0 la familia correspondiente cuando una regla ``rf.*`` /
  ``ri.*`` **sí se evaluó** (calcular corrió) y el resultado es 0 (p. ej.
  bajo mínimo UVT). Así no quedan RF/RI stale de una corrida previa.
- Si ninguna regla aplicó retención (gates / no aplica) y la cabecera tenía
  ``tot_valor_rete*`` > 0, se **limpian** RF/ICA y detalle (regresión doc
  pagado con reglas viejas). Con totales ya en 0 no se modifica nada.
- Si ``documento.retencion_manual`` es True, la corrida se omite (valores
  capturados no se pisan salvo ``forzar=True``).

Auditoría bajo rollback
-----------------------
Los logs de aborto se intentan persistir fuera de la txn del pagador
(conexión temporal con autocommit). Si falla, el motivo viaja en
``RetencionOrquestadorError.motivo`` (no depender solo del log).

Puntos de enganche
------------------
``documento_services`` / ``documento_item_services`` llaman
``RetencionesAutomaticasService.ejecutar_si_aplica`` al grabar/cerrar.
"""

from __future__ import annotations

import logging
import uuid
from copy import deepcopy
from decimal import Decimal
from typing import Any, Optional

from django.db import connection, connections, transaction

from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.log_retencion_aplicada import LogRetencionAplicada
from ewoa.inventory.services.retenciones.aplicador_documento import (
    AplicadorRetencionDocumento,
)
from ewoa.inventory.services.retenciones.constants import (
    FAMILIA_RETEFUENTE,
    FAMILIA_RETEICA,
    PREFIJO_REGLA_RETEFUENTE,
    PREFIJO_REGLA_RETEICA,
)
from ewoa.inventory.services.retenciones.contratos import (
    EjecucionOrquestador,
    ResultadoRetencion,
)
from ewoa.inventory.services.retenciones.registro_reglas import (
    asegurar_registro_default,
    listar_reglas_activas,
)
from ewoa.inventory.services.retenciones.resolver_contexto import (
    ResolverContextoRetencion,
    documento_aplica_orquestador,
)

logger = logging.getLogger(__name__)


def _sumar_bases_rf_aplicadas(detalle: dict[str, Any] | None) -> Decimal:
    """
    Suma bases de líneas RF que sí generaron valor (excluye omitidas).
    """
    if not detalle:
        return Decimal("0")
    total = Decimal("0")
    for linea in detalle.get("lineas") or []:
        if linea.get("omitido"):
            continue
        valor = Decimal(str(linea.get("valor") or 0))
        if valor <= 0:
            continue
        total += Decimal(str(linea.get("base") or 0))
    return total


class RetencionOrquestadorError(Exception):
    """
    Fallo irrecuperable del orquestador (regla rota / inconsistencia).
    """

    def __init__(
        self,
        message: str,
        *,
        documento_id: int | None = None,
        regla: str | None = None,
        ejecucion_id: uuid.UUID | None = None,
        motivo: str | None = None,
        detalle: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.documento_id = documento_id
        self.regla = regla
        self.ejecucion_id = ejecucion_id
        self.motivo = motivo or message
        self.detalle = detalle or {}


def _familia_regla(codigo: str) -> str | None:
    """
    Devuelve ``rf`` / ``ri`` según el prefijo del código de regla, o None.
    """
    if codigo.startswith(PREFIJO_REGLA_RETEFUENTE):
        return FAMILIA_RETEFUENTE
    if codigo.startswith(PREFIJO_REGLA_RETEICA):
        return FAMILIA_RETEICA
    return None


def _persistir_limpieza_retenciones_cabecera(
    documento: Documento,
    *,
    tot_rf: Decimal,
    tot_ri: Decimal,
    tocar_rf: bool,
    tocar_ri: bool,
) -> None:
    """
    Escribe cabecera RF/ICA y borra filas de impuesto de familias tocadas.
    """
    AplicadorRetencionDocumento.aplicar(
        documento,
        tot_valor_retefuente=tot_rf if tocar_rf else None,
        tot_valor_reteica=tot_ri if tocar_ri else None,
    )
    from ewoa.inventory.models.documento_impuesto import (
        DocumentoImpuesto,
        TipoDocumentoImpuestoChoices,
    )

    tipos_borrar: list[str] = []
    if tocar_rf:
        tipos_borrar.append(TipoDocumentoImpuestoChoices.RETEFUENTE)
    if tocar_ri:
        tipos_borrar.append(TipoDocumentoImpuestoChoices.RETEICA)
    if tipos_borrar:
        DocumentoImpuesto.objects.filter(
            documento_id=documento.id,
            tipo__in=tipos_borrar,
        ).delete()


def _crear_log_autocommit(**fields: Any) -> int | None:
    """
    Inserta un log con conexión temporal en autocommit para que sobreviva al rollback de
    ``atomic_tenant`` del pagar/cerrar.
    """
    src = connection.alias
    if src not in connections.databases:
        src = "default"
    tmp = f"retlog_{uuid.uuid4().hex[:12]}"
    connections.databases[tmp] = deepcopy(connections.databases[src])
    try:
        conn = connections[tmp]
        conn.ensure_connection()
        conn.set_autocommit(True)
        log = LogRetencionAplicada.objects.using(tmp).create(**fields)
        return log.id
    except Exception:
        logger.exception(
            "No se pudo persistir log retención fuera de transacción (doc=%s)",
            fields.get("documento_id"),
        )
        return None
    finally:
        try:
            connections[tmp].close()
        except Exception:
            pass
        connections.databases.pop(tmp, None)


def _crear_log_aborto(**fields: Any) -> int | None:
    """Persiste log de aborto priorizando conexión autocommit (sobrevive rollback del
    pagador).

    Si falla (p. ej. doc aún no visible en otra conexión), escribe en la conexión actual
    como best-effort y deja el motivo en la excepción de negocio.
    """
    log_id = _crear_log_autocommit(**fields)
    if log_id is not None:
        return log_id
    try:
        return LogRetencionAplicada.objects.create(**fields).id
    except Exception:
        logger.exception(
            "Fallback log retención también falló (doc=%s)",
            fields.get("documento_id"),
        )
        return None


class RetencionesAutomaticasService:
    """
    Punto único de entrada: ``ejecutar(documento)``.
    """

    @staticmethod
    def _cargar_documento(documento: Documento | int) -> Optional[Documento]:
        """
        Siempre rehidrata con select_related (evita lazy-loads en pagar/ítems).
        """
        pk = documento if isinstance(documento, int) else documento.pk
        try:
            return Documento.objects.select_related(
                "tipo_de_documento",
                "tercero",
                "factura_origen",
            ).get(id=pk)
        except Documento.DoesNotExist:
            logger.warning("Orquestador retención: documento %s no existe", pk)
            return None

    @staticmethod
    def ejecutar(
        documento: Documento | int,
        *,
        forzar: bool = False,
    ) -> Optional[EjecucionOrquestador]:
        """Dispara el orquestador para FC / FV / DocSoporte, y NC venta cuando la
        factura origen tiene retenciones registradas.

        Conserva historial de ``LogRetencionAplicada`` por ``ejecucion_id``. La consulta
        “última corrida” filtra por el ``ejecucion_id`` más reciente.
        """
        asegurar_registro_default()

        documento = RetencionesAutomaticasService._cargar_documento(documento)
        if documento is None:
            return None

        if not forzar:
            from ewoa.core.services.retenciones_terceros_config import (
                debe_omitir_calculo_retenciones_automaticas,
            )

            if debe_omitir_calculo_retenciones_automaticas(documento):
                logger.info(
                    "Orquestador retención omitido (config terceros) doc=%s",
                    documento.id,
                )
                return None

        if not forzar and not documento_aplica_orquestador(documento):
            return None

        # Override manual: no recalcular ni pisar totales (mapa / spec §3.4).
        if getattr(documento, "retencion_manual", False) and not forzar:
            logger.info(
                "Orquestador retención omitido (retencion_manual) doc=%s",
                documento.id,
            )
            return EjecucionOrquestador(
                documento_id=documento.id,
                reglas_evaluadas=0,
                reglas_aplicadas=0,
                tot_valor_retefuente=Decimal(str(documento.tot_valor_retefuente or 0)),
                tot_valor_reteica=Decimal(str(documento.tot_valor_reteica or 0)),
                motivo_resumen="Retención manual: orquestador no recalcula.",
                logs_ids=[],
            )

        contexto = ResolverContextoRetencion.resolver(documento)
        reglas = listar_reglas_activas()
        ejecucion_id = uuid.uuid4()

        tot_rf = Decimal("0")
        tot_ri = Decimal("0")
        tocar_rf = False
        tocar_ri = False
        rf_regla_aplicada: str | None = None
        ri_regla_aplicada: str | None = None
        aplicadas = 0
        logs_ids: list[int] = []
        motivos_aplicados: list[str] = []
        error_regla: Exception | None = None
        codigo_regla_fallida: str | None = None
        logs_aborto_pendientes: list[dict[str, Any]] = []
        motivo_resumen = ""
        detalle_rf_aplicado: dict[str, Any] | None = None
        detalle_ri_aplicado: dict[str, Any] | None = None

        with transaction.atomic():
            if not reglas:
                log = LogRetencionAplicada.objects.create(
                    documento_id=documento.id,
                    ejecucion_id=ejecucion_id,
                    regla_ejecutada="orquestador.sin_reglas_registradas",
                    aplico=False,
                    motivo="No hay reglas de retención registradas en el dispatcher.",
                    valor_calculado=Decimal("0"),
                )
                logs_ids.append(log.id)
                return EjecucionOrquestador(
                    documento_id=documento.id,
                    reglas_evaluadas=0,
                    reglas_aplicadas=0,
                    tot_valor_retefuente=Decimal(
                        str(documento.tot_valor_retefuente or 0)
                    ),
                    tot_valor_reteica=Decimal(str(documento.tot_valor_reteica or 0)),
                    motivo_resumen=log.motivo,
                    logs_ids=logs_ids,
                )

            for regla in reglas:
                try:
                    contexto.meta["tot_rf_acumulado"] = tot_rf
                    if detalle_rf_aplicado:
                        contexto.meta["base_rf_aplicada"] = _sumar_bases_rf_aplicadas(
                            detalle_rf_aplicado
                        )
                    if not regla.aplica(contexto):
                        motivo = regla.motivo_no_aplica(contexto)
                        log = LogRetencionAplicada.objects.create(
                            documento_id=documento.id,
                            ejecucion_id=ejecucion_id,
                            regla_ejecutada=regla.codigo,
                            aplico=False,
                            motivo=motivo or "no aplica",
                            valor_calculado=Decimal("0"),
                            detalle={"descripcion_regla": regla.descripcion},
                        )
                        logs_ids.append(log.id)
                        continue

                    resultado = regla.calcular(contexto)
                    if not isinstance(resultado, ResultadoRetencion):
                        raise TypeError(
                            f"{regla.codigo}.calcular debe devolver ResultadoRetencion"
                        )

                    v_rf = Decimal(str(resultado.valor_retefuente or 0))
                    v_ri = Decimal(str(resultado.valor_reteica or 0))
                    valor = v_rf + v_ri

                    if resultado.aplico:
                        familia = _familia_regla(regla.codigo)
                        if familia == "rf":
                            if rf_regla_aplicada is not None:
                                raise RetencionOrquestadorError(
                                    f"Más de una regla RF aplicada "
                                    f"({rf_regla_aplicada} y {regla.codigo})",
                                    documento_id=documento.id,
                                    regla=regla.codigo,
                                    ejecucion_id=ejecucion_id,
                                    motivo=(
                                        "Exclusividad RF violada: dos reglas rf.* "
                                        "aplicaron en la misma corrida."
                                    ),
                                )
                            rf_regla_aplicada = regla.codigo
                            tot_rf = v_rf
                            tocar_rf = True
                            detalle_rf_aplicado = resultado.detalle or {}
                            contexto.meta["base_rf_aplicada"] = (
                                _sumar_bases_rf_aplicadas(detalle_rf_aplicado)
                            )
                        elif familia == "ri":
                            if ri_regla_aplicada is not None:
                                raise RetencionOrquestadorError(
                                    f"Más de una regla RI aplicada "
                                    f"({ri_regla_aplicada} y {regla.codigo})",
                                    documento_id=documento.id,
                                    regla=regla.codigo,
                                    ejecucion_id=ejecucion_id,
                                    motivo=(
                                        "Exclusividad RI violada: dos reglas ri.* "
                                        "aplicaron en la misma corrida."
                                    ),
                                )
                            ri_regla_aplicada = regla.codigo
                            tot_ri = v_ri
                            tocar_ri = True
                            detalle_ri_aplicado = resultado.detalle or {}
                        else:
                            # Reglas de test / sin prefijo: acumulan lo que aporten.
                            if v_rf:
                                tot_rf += v_rf
                                tocar_rf = True
                                if resultado.detalle:
                                    detalle_rf_aplicado = resultado.detalle
                            if v_ri:
                                tot_ri += v_ri
                                tocar_ri = True
                                if resultado.detalle:
                                    detalle_ri_aplicado = resultado.detalle
                            if not v_rf and not v_ri:
                                # aplico=True sin montos: no tocar cabecera
                                pass
                        aplicadas += 1
                        motivos_aplicados.append(f"{regla.codigo}: {resultado.motivo}")
                    else:
                        # Regla candidata que calculó y concluyó 0 (bajo mínimo,
                        # omitidos, sin RF previo para ICA, etc.): marcar familia
                        # para limpiar stale en cabecera/detalle.
                        familia = _familia_regla(regla.codigo)
                        detalle = resultado.detalle or {}
                        if familia == FAMILIA_RETEFUENTE and detalle.get("lineas"):
                            tocar_rf = True
                            tot_rf = Decimal("0")
                            detalle_rf_aplicado = {}
                        elif familia == FAMILIA_RETEICA:
                            # No exigir "base" en detalle: ri.municipal sale sin
                            # base cuando no hubo RF, y antes dejaba RI stale
                            # (p. ej. FC editada bajo umbral UVT tras un cálculo
                            # con base mayor).
                            tocar_ri = True
                            tot_ri = Decimal("0")
                            detalle_ri_aplicado = {}

                    log = LogRetencionAplicada.objects.create(
                        documento_id=documento.id,
                        ejecucion_id=ejecucion_id,
                        regla_ejecutada=regla.codigo,
                        aplico=bool(resultado.aplico),
                        motivo=resultado.motivo,
                        valor_calculado=valor,
                        valor_retefuente=v_rf,
                        valor_reteica=v_ri,
                        detalle={
                            "descripcion_regla": regla.descripcion,
                            **(resultado.detalle or {}),
                        },
                    )
                    logs_ids.append(log.id)
                except RetencionOrquestadorError as exc:
                    logger.exception(
                        "Orquestador retención abortó en documento %s",
                        documento.id,
                    )
                    codigo_regla_fallida = exc.regla or getattr(
                        regla, "codigo", "regla.desconocida"
                    )
                    logs_aborto_pendientes.append(
                        {
                            "documento_id": documento.id,
                            "ejecucion_id": ejecucion_id,
                            "regla_ejecutada": codigo_regla_fallida,
                            "aplico": False,
                            "motivo": exc.motivo,
                            "valor_calculado": Decimal("0"),
                            "detalle": {
                                "abortado": True,
                                **(exc.detalle or {}),
                            },
                        }
                    )
                    error_regla = exc
                    break
                except Exception as exc:
                    logger.exception(
                        "Regla retención %s falló en documento %s — aborta corrida",
                        getattr(regla, "codigo", "?"),
                        documento.id,
                    )
                    codigo_regla_fallida = getattr(regla, "codigo", "regla.desconocida")
                    logs_aborto_pendientes.append(
                        {
                            "documento_id": documento.id,
                            "ejecucion_id": ejecucion_id,
                            "regla_ejecutada": codigo_regla_fallida,
                            "aplico": False,
                            "motivo": (
                                f"Error al evaluar regla (corrida abortada): {exc}"
                            ),
                            "valor_calculado": Decimal("0"),
                            "detalle": {"error": str(exc), "abortado": True},
                        }
                    )
                    error_regla = exc
                    break

            if error_regla is not None:
                logs_aborto_pendientes.append(
                    {
                        "documento_id": documento.id,
                        "ejecucion_id": ejecucion_id,
                        "regla_ejecutada": "orquestador.aborto",
                        "aplico": False,
                        "motivo": (
                            f"Corrida abortada por fallo en {codigo_regla_fallida}; "
                            "no se modificaron totales de retención."
                        ),
                        "valor_calculado": Decimal("0"),
                        "detalle": {"regla": codigo_regla_fallida},
                    }
                )
                transaction.set_rollback(True)
            elif aplicadas == 0:
                rf_prev = Decimal(str(documento.tot_valor_retefuente or 0))
                ri_prev = Decimal(str(documento.tot_valor_reteica or 0))
                if tocar_rf or tocar_ri:
                    _persistir_limpieza_retenciones_cabecera(
                        documento,
                        tot_rf=tot_rf,
                        tot_ri=tot_ri,
                        tocar_rf=tocar_rf,
                        tocar_ri=tocar_ri,
                    )
                    resumen = (
                        "Reglas evaluaron retención en 0 "
                        "(p. ej. bajo mínimo); se actualizó cabecera/detalle."
                    )
                    log = LogRetencionAplicada.objects.create(
                        documento_id=documento.id,
                        ejecucion_id=ejecucion_id,
                        regla_ejecutada="orquestador.cero_tras_evaluacion",
                        aplico=False,
                        motivo=resumen,
                        valor_calculado=Decimal("0"),
                        detalle={
                            "calidad_tercero": (
                                contexto.calidad_tercero.calidad.value
                                if contexto.calidad_tercero
                                else None
                            ),
                            "clase_operacion": contexto.clase_operacion.value,
                            "items": len(contexto.items),
                            "tocar_rf": tocar_rf,
                            "tocar_ri": tocar_ri,
                            "cabecera_intacta": False,
                        },
                    )
                    logs_ids.append(log.id)
                    motivo_resumen = resumen
                else:
                    if rf_prev > 0 or ri_prev > 0:
                        tocar_rf = True
                        tocar_ri = True
                        tot_rf = Decimal("0")
                        tot_ri = Decimal("0")
                        _persistir_limpieza_retenciones_cabecera(
                            documento,
                            tot_rf=tot_rf,
                            tot_ri=tot_ri,
                            tocar_rf=True,
                            tocar_ri=True,
                        )
                        resumen = (
                            "Las reglas vigentes no aplican retención automática; "
                            "se limpiaron totales RF/ICA anteriores del documento."
                        )
                        regla_resumen = "orquestador.limpieza_sin_aplicacion"
                        cabecera_intacta = False
                    else:
                        resumen = (
                            "Ninguna regla aplicó retención automática; "
                            "totales de retención permanecen en 0."
                        )
                        regla_resumen = "orquestador.sin_aplicacion"
                        cabecera_intacta = True
                    log = LogRetencionAplicada.objects.create(
                        documento_id=documento.id,
                        ejecucion_id=ejecucion_id,
                        regla_ejecutada=regla_resumen,
                        aplico=False,
                        motivo=resumen,
                        valor_calculado=Decimal("0"),
                        detalle={
                            "calidad_tercero": (
                                contexto.calidad_tercero.calidad.value
                                if contexto.calidad_tercero
                                else None
                            ),
                            "clase_operacion": contexto.clase_operacion.value,
                            "items": len(contexto.items),
                            "cabecera_intacta": cabecera_intacta,
                            "rf_previo": str(rf_prev),
                            "ri_previo": str(ri_prev),
                        },
                    )
                    logs_ids.append(log.id)
                    motivo_resumen = resumen
            else:
                motivo_resumen = "; ".join(motivos_aplicados)
                AplicadorRetencionDocumento.aplicar(
                    documento,
                    tot_valor_retefuente=tot_rf if tocar_rf else None,
                    tot_valor_reteica=tot_ri if tocar_ri else None,
                )
                from ewoa.inventory.services.retenciones.documento_impuesto_service import (
                    sincronizar_desde_detalle_orquestador,
                    sincronizar_desde_totales_cabecera,
                )

                es_decl = bool(
                    getattr(
                        getattr(contexto, "calidad_tercero", None),
                        "es_declarante",
                        False,
                    )
                )
                if detalle_rf_aplicado or tot_ri > 0:
                    base_ri = Decimal("0")
                    pct_ri = Decimal("0")
                    if detalle_ri_aplicado:
                        base_ri = Decimal(str(detalle_ri_aplicado.get("base") or 0))
                        # valor_por_1000 → aproximar % para UI
                        vpm = Decimal(
                            str(detalle_ri_aplicado.get("valor_por_1000") or 0)
                        )
                        pct_ri = (vpm / Decimal("10")).quantize(Decimal("0.000001"))
                    sincronizar_desde_detalle_orquestador(
                        documento,
                        detalle_rf=detalle_rf_aplicado if tocar_rf else None,
                        valor_ri=tot_ri if tocar_ri else Decimal("0"),
                        base_ri=base_ri,
                        porcentaje_ri=pct_ri,
                        es_declarante=es_decl,
                    )
                else:
                    sincronizar_desde_totales_cabecera(documento)

        if error_regla is not None:
            for payload in logs_aborto_pendientes:
                log_id = _crear_log_aborto(**payload)
                if log_id is not None:
                    logs_ids.append(log_id)
            motivo = (
                getattr(error_regla, "motivo", None)
                or f"Orquestador abortado (regla={codigo_regla_fallida}): {error_regla}"
            )
            raise RetencionOrquestadorError(
                f"Orquestador de retenciones abortado "
                f"(regla={codigo_regla_fallida}): {error_regla}",
                documento_id=documento.id,
                regla=codigo_regla_fallida,
                ejecucion_id=ejecucion_id,
                motivo=motivo,
                detalle={"logs_ids": logs_ids},
            ) from error_regla

        if aplicadas == 0:
            return EjecucionOrquestador(
                documento_id=documento.id,
                reglas_evaluadas=len(reglas),
                reglas_aplicadas=0,
                tot_valor_retefuente=Decimal(str(documento.tot_valor_retefuente or 0)),
                tot_valor_reteica=Decimal(str(documento.tot_valor_reteica or 0)),
                motivo_resumen=motivo_resumen,
                logs_ids=logs_ids,
            )

        documento.refresh_from_db(fields=["tot_valor_retefuente", "tot_valor_reteica"])
        return EjecucionOrquestador(
            documento_id=documento.id,
            reglas_evaluadas=len(reglas),
            reglas_aplicadas=aplicadas,
            tot_valor_retefuente=Decimal(str(documento.tot_valor_retefuente or 0)),
            tot_valor_reteica=Decimal(str(documento.tot_valor_reteica or 0)),
            motivo_resumen=motivo_resumen,
            logs_ids=logs_ids,
        )

    @staticmethod
    def ejecutar_si_aplica(
        documento: Documento | int,
    ) -> Optional[EjecucionOrquestador]:
        """Hook de grabación: corre el orquestador si el documento es FV/FC/DS, o NC
        venta con factura origen que tenga retenciones, y no tiene ``retencion_manual``.

        Equivale a ``ejecutar(..., forzar=False)``.
        """
        return RetencionesAutomaticasService.ejecutar(documento, forzar=False)

    @staticmethod
    def resumen_ultima_ejecucion(documento_id: int) -> list[dict[str, Any]]:
        """
        Última corrida del orquestador (filas de ``LogRetencionAplicada``).
        """
        ultimo = (
            LogRetencionAplicada.objects.filter(documento_id=documento_id)
            .order_by("-created_at", "-id")
            .values_list("ejecucion_id", flat=True)
            .first()
        )
        if ultimo is None:
            return []
        qs = (
            LogRetencionAplicada.objects.filter(
                documento_id=documento_id, ejecucion_id=ultimo
            )
            .order_by("id")
            .values(
                "regla_ejecutada",
                "aplico",
                "motivo",
                "valor_calculado",
                "valor_retefuente",
                "valor_reteica",
                "created_at",
                "ejecucion_id",
            )
        )
        return list(qs)
