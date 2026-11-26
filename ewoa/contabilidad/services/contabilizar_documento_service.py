"""
Contabilización automática de documentos desde eventos (HU-CTB-002 F3).
"""

# pylint: disable=cyclic-import,duplicate-code,too-many-branches
# pylint: disable=too-many-arguments,too-many-locals

from __future__ import annotations

import logging
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    INTERFAZADO,
    PENDIENTE_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_NOMINA,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.constants.nomina_contabilidad import FK_DOCUMENTO_CT_POR_BLOQUE
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtDatoRequeridoError
from ewoa.contabilidad.errors.errores_nomina_regla_contable import (
    mensaje_nomina_contabilizar_cola,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.documento_ct_item_service import (
    DocumentoCtItemService,
    propagar_observaciones_cabecera_en_items_vacios,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.services.mensajes_error_contabilidad import (
    contabilidad_api_a_regla,
    texto_error_evento_cola,
)
from ewoa.contabilidad.services.motor_reglas_contables.cxc_v1 import MotorReglasCxcV1
from ewoa.contabilidad.services.motor_reglas_contables.cxp_v1 import MotorReglasCxpV1
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    error_centro_costo_desde_linea_asiento,
    etiqueta_documento,
    etiqueta_egreso_cxp,
    etiqueta_pos_recibo,
    etiqueta_recibo_cxc,
    observaciones_cabecera_documento_ct,
)
from ewoa.contabilidad.services.motor_reglas_contables.nomina_reglas import (
    MotorReglasNomina,
)
from ewoa.contabilidad.services.motor_reglas_contables.pos_v1 import MotorReglasPosV1
from ewoa.contabilidad.services.nomina_contabilidad_persistir_service import (
    NominaContabilidadPersistirService,
)
from ewoa.contabilidad.services.notificacion_contabilidad_service import (
    notificar_contabilizacion_exitosa,
    notificar_pendiente_contabilidad,
)
from ewoa.contabilidad.services.tipo_comprobante_service import (
    _obtener_vinculado_cxc,
    _obtener_vinculado_cxp,
    _obtener_vinculado_inventario,
    _obtener_vinculado_pos_egreso,
    _obtener_vinculado_pos_ingreso,
)
from ewoa.core.middleware import (
    clear_current_db_name,
    get_current_db_name,
    set_current_db_name,
)
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.cxc.models.recibo import (
    EstadoInterfazContabilidadChoices as EstadoInterfazCxcChoices,
)
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.cxp.models.egreso_pago import (
    EstadoInterfazContabilidadChoices as EstadoInterfazCxpChoices,
)
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.nomina.models.liquidacion import NominaEncabezado
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices as EstadoInterfazPosChoices,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

logger = logging.getLogger(__name__)
LOG_PREFIX = "[CTB_CONSUMIDOR]"
_MSG_EVENTO_SIN_DOCUMENTO_ID = (
    "El evento de contabilización no incluye el identificador del documento."
)
_MSG_SIN_USUARIO_DOCT_CT = (
    "No hay usuario con permiso para crear comprobantes contables. "
    "Asigne el permiso «add_documentoct» a un usuario activo o "
    "active un superusuario."
)

User = get_user_model()


class ContabilizarDocumentoService:
    """
    Procesa eventos ``contabilizar.documento`` y persiste ``DocumentoCt``.
    """

    @classmethod
    def procesar_envelope(cls, envelope: EventEnvelope) -> dict[str, Any]:
        if envelope.event_type != EVENT_CONTABILIZAR_DOCUMENTO:
            return {"procesado": False, "motivo": "event_type_ignorado"}

        db_alias = get_company_db_name(envelope.tenant_id)
        if not db_alias:
            raise ContabilizarDocumentoError(
                "CTBEVT_020",
                f"No se resolvió BD para tenant {envelope.tenant_id}.",
            )

        set_current_db_name(db_alias)
        evento: EventoCola | None = None
        try:
            evento = EventOutboxService.buscar_por_correlation(
                envelope.tenant_id,
                envelope.correlation_id,
            )

            resultado: dict[str, Any] | None = None
            with transaction.atomic(using=db_alias):
                if evento is not None:
                    EventOutboxService.marcar_procesando(evento.pk)
                origen = (envelope.payload or {}).get("origen")
                if origen == ORIGEN_INVENTORY:
                    resultado = cls._procesar_inventario(envelope, evento)
                elif origen == ORIGEN_CXC:
                    resultado = cls._procesar_cxc(envelope, evento)
                elif origen == ORIGEN_CXP:
                    resultado = cls._procesar_cxp(envelope, evento)
                elif origen == ORIGEN_POS:
                    resultado = cls._procesar_pos(envelope, evento)
                elif origen == ORIGEN_NOMINA:
                    resultado = cls._procesar_nomina(envelope, evento)
                else:
                    raise ContabilizarDocumentoReglaError(
                        "CTBEVT_021",
                        (
                            f"Origen de contabilización «{origen}» no reconocido. "
                            "Orígenes válidos: inventario, cxc, cxp, pos, nomina."
                        ),
                    )
                if evento is not None:
                    EventOutboxService.marcar_completado(evento.pk)

            cls._notificar_exito_si_aplica(envelope, resultado, db_alias)
            return resultado or {"procesado": False}
        except (PeriodoClosedError, PeriodoNotFoundError) as exc:
            regla = cls._error_periodo_a_regla(exc, envelope)
            cls._registrar_fallo_regla(envelope, evento, regla)
            return {
                "procesado": False,
                "error": regla.code,
                "mensaje": regla.message,
            }
        except ContabilidadError as exc:
            regla = contabilidad_api_a_regla(exc)
            cls._registrar_fallo_regla(envelope, evento, regla)
            return {
                "procesado": False,
                "error": regla.code,
                "mensaje": regla.message,
            }
        except ContabilizarDocumentoReglaError as exc:
            cls._registrar_fallo_regla(envelope, evento, exc)
            return {
                "procesado": False,
                "error": exc.code,
                "mensaje": exc.message,
            }
        finally:
            clear_current_db_name()

    @staticmethod
    def _error_periodo_a_regla(
        exc: PeriodoClosedError | PeriodoNotFoundError,
        envelope: EventEnvelope,
    ) -> ContabilizarDocumentoReglaError:
        documento_id = (envelope.payload or {}).get("documento_id")
        origen = (envelope.payload or {}).get("origen")
        ref = ""
        if documento_id and origen == ORIGEN_INVENTORY:
            doc = (
                Documento.objects.filter(pk=documento_id)
                .only("fecha", "prefijo", "numero_documento", "tipo_de_documento_id")
                .select_related("tipo_de_documento")
                .first()
            )
            if doc is not None:
                ref = f" ({etiqueta_documento(doc)}, fecha {doc.fecha})"
        elif documento_id:
            ref = f" (documento {documento_id})"

        if isinstance(exc, PeriodoClosedError):
            return ContabilizarDocumentoReglaError(
                "CTBEVT_026",
                (
                    f"La fecha del comprobante{ref} corresponde a un período "
                    "cerrado. Abra el período en Contabilidad → Períodos o "
                    "ajuste la fecha del documento."
                ),
            )
        return ContabilizarDocumentoReglaError(
            "CTBEVT_027",
            (
                f"No existe período contable abierto para la fecha del "
                f"comprobante{ref}. Cree y abra el período en "
                "Contabilidad → Períodos."
            ),
        )

    @staticmethod
    def _adicionar_linea_contable(
        user,
        linea,
        documento_ct_id: int,
        linea_a_payload,
        *,
        documento=None,
        origen: str | None = None,
        observaciones_cabecera: str | None = None,
    ) -> None:
        payload = linea_a_payload(linea, documento_ct_id)
        if observaciones_cabecera is not None:
            payload["observaciones"] = str(observaciones_cabecera).strip()
        try:
            DocumentoCtItemService.adicionar(
                user,
                payload,
                registrar_ajuste_manual=False,
            )
        except DocumentoCtDatoRequeridoError as exc:
            detail = getattr(exc, "detail", {}) or {}
            errors = detail.get("errors") or []
            field = ""
            if errors and isinstance(errors[0], dict):
                field = str(errors[0].get("field") or "")
            if field == "centro_costo":
                raise error_centro_costo_desde_linea_asiento(
                    linea,
                    documento=documento,
                    origen=origen,
                ) from exc
            raise contabilidad_api_a_regla(exc) from exc

    @staticmethod
    def _notificar_exito_si_aplica(
        envelope: EventEnvelope,
        resultado: dict[str, Any] | None,
        db_alias: str,
    ) -> None:
        if (
            not resultado
            or not resultado.get("procesado")
            or resultado.get("idempotente")
        ):
            return

        payload = envelope.payload or {}
        documento_id = payload.get("documento_id")
        origen = payload.get("origen")
        if not documento_id or not origen:
            return

        documento_ct_id = resultado.get("documento_ct_id")
        tenant_id = envelope.tenant_id
        payload = envelope.payload or {}
        usuario_disparador_id = payload.get("usuario_disparador_id")

        def _notificar() -> None:
            notificar_contabilizacion_exitosa(
                empresa_id=tenant_id,
                origen=origen,
                documento_id=documento_id,
                documento_ct_id=documento_ct_id,
                db_alias=db_alias,
                usuario_disparador_id=usuario_disparador_id,
            )

        transaction.on_commit(_notificar, using=db_alias)

    @classmethod
    def _procesar_inventario(
        cls,
        envelope: EventEnvelope,
        evento: EventoCola | None,
    ) -> dict[str, Any]:
        documento_id = (envelope.payload or {}).get("documento_id")
        if not documento_id:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_022",
                _MSG_EVENTO_SIN_DOCUMENTO_ID,
            )

        documento = (
            Documento.objects.select_related(
                "tipo_de_documento",
                "tercero",
                "usuario",
                "usuario__bodega",
                "usuario__bodega__centro_costo",
                "forma_de_pago",
            )
            .prefetch_related("documentos_pagos__forma_pago")
            .filter(pk=documento_id)
            .first()
        )
        if documento is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_023",
                (
                    f"No se encontró el documento de inventario (ID {documento_id}). "
                    "Verifique que no haya sido eliminado."
                ),
            )

        return cls.contabilizar_documento_inventario(documento, evento)

    @classmethod
    def contabilizar_documento_inventario(
        cls,
        documento: Documento,
        evento: EventoCola | None = None,
    ) -> dict[str, Any]:
        """Genera el asiento de inventario.

        No cambia de BD ni toca EventoCola.
        """
        from ewoa.inventory.errors.errores_documento import (
            DocumentoCorreoClasificacionPendienteError,
            DocumentoCorreoRevisionPendienteError,
        )
        from ewoa.inventory.services.correo_factura_compra.guards import (
            validar_factura_correo_para_cierre_contable,
        )

        try:
            validar_factura_correo_para_cierre_contable(documento)
        except (
            DocumentoCorreoClasificacionPendienteError,
            DocumentoCorreoRevisionPendienteError,
        ) as exc:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_CORREO_CLASIF",
                str(exc.detail["errors"][0]["message"]),
            ) from exc

        existente = DocumentoCt.objects.filter(
            documento_inv_origen_id=documento.pk,
            anulado=False,
        ).first()
        if existente is not None:
            cls._marcar_documento_interfazado(documento)
            logger.info(
                "%s idempotente doc_inv=%s documento_ct=%s",
                LOG_PREFIX,
                documento.pk,
                existente.pk,
            )
            return {
                "procesado": True,
                "idempotente": True,
                "documento_ct_id": existente.pk,
            }

        tipo_comprobante = _obtener_vinculado_inventario(documento.tipo_de_documento)
        if tipo_comprobante is None or not tipo_comprobante.activo:
            tipo_doc = documento.tipo_de_documento
            codigo = getattr(tipo_doc, "codigo", "el tipo de documento")
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_024",
                (
                    f"Para {etiqueta_documento(documento)} no hay tipo de "
                    f"comprobante contable vinculado a {codigo} o está "
                    "inactivo. Configure el vínculo en Contabilidad → "
                    "Tipos de comprobante."
                ),
            )

        from ewoa.contabilidad.services.contabilidad_ia_contabilizar_inventario_service import (  # noqa: E501
            ContabilidadIaContabilizarInventarioService,
        )
        from ewoa.contabilidad.services.contabilidad_metodo_ia_service import (
            ContabilidadMetodoIaService,
        )

        if ContabilidadMetodoIaService.usar_ia():
            return ContabilidadIaContabilizarInventarioService.contabilizar(
                documento,
                evento,
                tipo_comprobante=tipo_comprobante,
            )

        user = cls._resolver_usuario(documento)
        lineas = MotorReglasInventarioV1.generar_lineas(documento)
        documento_ct = cls._crear_documento_ct(user, documento, tipo_comprobante)

        obs_cabecera = documento_ct.observaciones or ""
        for linea in lineas:
            cls._adicionar_linea_contable(
                user,
                linea,
                documento_ct.pk,
                MotorReglasInventarioV1.linea_a_payload,
                documento=documento,
                observaciones_cabecera=obs_cabecera,
            )
        documento_ct.refresh_from_db()
        propagar_observaciones_cabecera_en_items_vacios(documento_ct)

        DocumentoCtService.cerrar_edicion(user, documento_ct.pk)
        cls._marcar_documento_interfazado(documento)

        logger.info(
            "%s ok doc_inv=%s documento_ct=%s evento_cola=%s",
            LOG_PREFIX,
            documento.pk,
            documento_ct.pk,
            getattr(evento, "pk", None),
        )
        return {
            "procesado": True,
            "documento_ct_id": documento_ct.pk,
            "lineas": len(lineas),
        }

    @classmethod
    def _procesar_cxc(
        cls,
        envelope: EventEnvelope,
        evento: EventoCola | None,
    ) -> dict[str, Any]:
        recibo_id = (envelope.payload or {}).get("documento_id")
        if not recibo_id:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_022",
                _MSG_EVENTO_SIN_DOCUMENTO_ID,
            )

        recibo = (
            ReciboCaja.objects.select_related(
                "bodega",
                "bodega__centro_costo",
                "tercero",
                "usuario",
            )
            .filter(pk=recibo_id)
            .first()
        )
        if recibo is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_042",
                (
                    f"No se encontró el recibo de caja CxC (ID {recibo_id}). "
                    "Verifique que no haya sido eliminado."
                ),
            )

        existente = DocumentoCt.objects.filter(
            recibo_origen_id=recibo.pk,
            anulado=False,
        ).first()
        if existente is not None:
            cls._marcar_recibo_interfazado(recibo)
            logger.info(
                "%s idempotente recibo_cxc=%s documento_ct=%s",
                LOG_PREFIX,
                recibo.pk,
                existente.pk,
            )
            return {
                "procesado": True,
                "idempotente": True,
                "documento_ct_id": existente.pk,
            }

        tipo_comprobante = _obtener_vinculado_cxc()
        if tipo_comprobante is None or not tipo_comprobante.activo:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_043",
                (
                    f"Para {etiqueta_recibo_cxc(recibo)} no hay tipo de "
                    "comprobante activo para recibos CxC. Configure "
                    "Contabilidad → Tipos de comprobante."
                ),
            )

        from ewoa.contabilidad.services.contabilidad_ia_contabilizar_cxc_service import (  # noqa: E501
            ContabilidadIaContabilizarCxcService,
        )
        from ewoa.contabilidad.services.contabilidad_metodo_ia_service import (
            ContabilidadMetodoIaService,
        )

        if ContabilidadMetodoIaService.usar_ia():
            return ContabilidadIaContabilizarCxcService.contabilizar(
                recibo,
                evento,
                tipo_comprobante=tipo_comprobante,
            )

        user = cls._resolver_usuario_recibo(recibo)
        lineas = MotorReglasCxcV1.generar_lineas(recibo)
        documento_ct = cls._crear_documento_ct_cxc(user, recibo, tipo_comprobante)

        obs_cabecera = documento_ct.observaciones or ""
        for linea in lineas:
            cls._adicionar_linea_contable(
                user,
                linea,
                documento_ct.pk,
                MotorReglasCxcV1.linea_a_payload,
                origen="cxc",
                observaciones_cabecera=obs_cabecera,
            )
        documento_ct.refresh_from_db()
        propagar_observaciones_cabecera_en_items_vacios(documento_ct)

        DocumentoCtService.cerrar_edicion(user, documento_ct.pk)
        cls._marcar_recibo_interfazado(recibo)

        logger.info(
            "%s ok recibo_cxc=%s documento_ct=%s evento_cola=%s",
            LOG_PREFIX,
            recibo.pk,
            documento_ct.pk,
            getattr(evento, "pk", None),
        )
        return {
            "procesado": True,
            "documento_ct_id": documento_ct.pk,
            "lineas": len(lineas),
        }

    @classmethod
    def _crear_documento_ct_cxc(
        cls,
        user,
        recibo: ReciboCaja,
        tipo_comprobante: TipoComprobante,
    ) -> DocumentoCt:
        fecha = recibo.fecha
        prefijo = recibo.bodega.prefijo if recibo.bodega_id else ""
        payload = {
            "tipo_comprobante": tipo_comprobante.pk,
            "prefijo": prefijo,
            "numero_documento": recibo.numero_recibo,
            "anio": fecha.year,
            "mes": fecha.month,
            "dia": fecha.day,
            "tercero": recibo.tercero_id,
            "documento_externo": (
                f"{prefijo}-{recibo.tipo_documento_recibo}-{recibo.numero_recibo}"[:50]
            ),
            "observaciones": (
                observaciones_cabecera_documento_ct(
                    etiqueta_origen=f"recibo CxC {recibo.tipo_documento_recibo}",
                    prefijo=prefijo or "",
                    numero=recibo.numero_recibo,
                )
            )[:250],
        }
        documento_ct = DocumentoCtService.adicionar(user, payload)
        DocumentoCt.objects.filter(pk=documento_ct.pk).update(
            recibo_origen_id=recibo.pk,
        )
        documento_ct.recibo_origen_id = recibo.pk
        return documento_ct

    @classmethod
    def _procesar_cxp(
        cls,
        envelope: EventEnvelope,
        evento: EventoCola | None,
    ) -> dict[str, Any]:
        egreso_id = (envelope.payload or {}).get("documento_id")
        if not egreso_id:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_022",
                _MSG_EVENTO_SIN_DOCUMENTO_ID,
            )

        egreso = (
            EgresoPago.objects.select_related("bodega", "tercero", "usuario")
            .filter(pk=egreso_id)
            .first()
        )
        if egreso is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_062",
                (
                    f"No se encontró el egreso CxP (ID {egreso_id}). "
                    "Verifique que no haya sido eliminado."
                ),
            )

        existente = DocumentoCt.objects.filter(
            comp_egreso_origen_id=egreso.pk,
            anulado=False,
        ).first()
        if existente is not None:
            cls._marcar_egreso_interfazado(egreso)
            logger.info(
                "%s idempotente egreso_cxp=%s documento_ct=%s",
                LOG_PREFIX,
                egreso.pk,
                existente.pk,
            )
            return {
                "procesado": True,
                "idempotente": True,
                "documento_ct_id": existente.pk,
            }

        tipo_comprobante = _obtener_vinculado_cxp()
        if tipo_comprobante is None or not tipo_comprobante.activo:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_063",
                (
                    f"Para {etiqueta_egreso_cxp(egreso)} no hay tipo de "
                    "comprobante activo para egresos CxP. Configure "
                    "Contabilidad → Tipos de comprobante."
                ),
            )

        user = cls._resolver_usuario_egreso(egreso)
        lineas = MotorReglasCxpV1.generar_lineas(egreso)
        documento_ct = cls._crear_documento_ct_cxp(user, egreso, tipo_comprobante)

        obs_cabecera = documento_ct.observaciones or ""
        for linea in lineas:
            cls._adicionar_linea_contable(
                user,
                linea,
                documento_ct.pk,
                MotorReglasCxpV1.linea_a_payload,
                origen="cxp",
                observaciones_cabecera=obs_cabecera,
            )
        documento_ct.refresh_from_db()
        propagar_observaciones_cabecera_en_items_vacios(documento_ct)

        DocumentoCtService.cerrar_edicion(user, documento_ct.pk)
        cls._marcar_egreso_interfazado(egreso)

        logger.info(
            "%s ok egreso_cxp=%s documento_ct=%s evento_cola=%s",
            LOG_PREFIX,
            egreso.pk,
            documento_ct.pk,
            getattr(evento, "pk", None),
        )
        return {
            "procesado": True,
            "documento_ct_id": documento_ct.pk,
            "lineas": len(lineas),
        }

    @classmethod
    def _crear_documento_ct_cxp(
        cls,
        user,
        egreso: EgresoPago,
        tipo_comprobante: TipoComprobante,
    ) -> DocumentoCt:
        fecha = egreso.fecha
        prefijo = egreso.bodega.prefijo if egreso.bodega_id else ""
        tipo_label = (
            "comprobante_egreso"
            if egreso.tipo_documento_egreso == 1
            else "nota_credito"
        )
        payload = {
            "tipo_comprobante": tipo_comprobante.pk,
            "prefijo": prefijo,
            "numero_documento": egreso.numero_egreso,
            "anio": fecha.year,
            "mes": fecha.month,
            "dia": fecha.day,
            "tercero": egreso.tercero_id,
            "documento_externo": (
                f"{prefijo}-{tipo_label}-{egreso.numero_egreso}"[:50]
            ),
            "observaciones": (
                observaciones_cabecera_documento_ct(
                    etiqueta_origen=f"egreso CxP {tipo_label}",
                    prefijo=prefijo or "",
                    numero=egreso.numero_egreso,
                )
            )[:250],
        }
        documento_ct = DocumentoCtService.adicionar(user, payload)
        DocumentoCt.objects.filter(pk=documento_ct.pk).update(
            comp_egreso_origen_id=egreso.pk,
        )
        documento_ct.comp_egreso_origen_id = egreso.pk
        return documento_ct

    @staticmethod
    def _nomina_bloques_interfazados(
        enc: NominaEncabezado,
        motor: Any,
    ) -> bool:
        vistos = False
        for bloque, lineas in motor.bloques.items():
            if not lineas:
                continue
            vistos = True
            fk = FK_DOCUMENTO_CT_POR_BLOQUE.get(bloque)
            if not fk:
                return False
            ct_id = getattr(enc, fk, None)
            if not ct_id:
                return False
            if not DocumentoCt.objects.filter(pk=ct_id, anulado=False).exists():
                return False
        return vistos

    @classmethod
    def _procesar_nomina(
        cls,
        envelope: EventEnvelope,
        evento: EventoCola | None,
    ) -> dict[str, Any]:
        """
        Valida motor, persiste DocumentoCt por bloque y marca interfaz.
        """
        enc_id = (envelope.payload or {}).get("documento_id")
        if not enc_id:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_022",
                _MSG_EVENTO_SIN_DOCUMENTO_ID,
            )
        enc = NominaEncabezado.objects.filter(pk=enc_id).first()
        if enc is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_068",
                f"No se encontró la nómina {enc_id} para contabilizar.",
            )
        motor = MotorReglasNomina.generar(enc)
        if motor.pendientes:
            NominaEncabezado.objects.filter(pk=enc_id).update(
                estado_interfaz_contabilidad=PENDIENTE_CONTABILIDAD,
            )
            raise ContabilizarDocumentoReglaError(
                "NOMCTB_011",
                mensaje_nomina_contabilizar_cola("NOMCTB_011"),
            )
        if any(v != 0 for v in motor.diferencia.values()):
            NominaEncabezado.objects.filter(pk=enc_id).update(
                estado_interfaz_contabilidad=PENDIENTE_CONTABILIDAD,
            )
            raise ContabilizarDocumentoReglaError(
                "NOMCTB_012",
                mensaje_nomina_contabilizar_cola("NOMCTB_012"),
            )
        if cls._nomina_bloques_interfazados(enc, motor):
            NominaEncabezado.objects.filter(pk=enc_id).update(
                estado_interfaz_contabilidad=INTERFAZADO,
            )
            return {
                "procesado": True,
                "idempotente": True,
                "origen": ORIGEN_NOMINA,
                "encabezado_id": enc_id,
            }
        payload = envelope.payload or {}
        fecha_raw = payload.get("fecha_contable")
        if fecha_raw:
            from datetime import date as date_cls

            fecha = date_cls.fromisoformat(str(fecha_raw)[:10])
        else:
            fecha = enc.fecha_fin or enc.fecha_pago
        if fecha is None:
            raise ContabilizarDocumentoReglaError(
                "NOMCTB_013",
                mensaje_nomina_contabilizar_cola("NOMCTB_013"),
            )
        user = cls._resolver_usuario_nomina(enc, payload)
        doc_ids = NominaContabilidadPersistirService.persistir_comprobantes(
            user,
            enc,
            motor,
            fecha,
        )
        NominaEncabezado.objects.filter(pk=enc_id).update(
            estado_interfaz_contabilidad=INTERFAZADO,
        )
        principal = doc_ids.get("nom") or next(iter(doc_ids.values()), None)
        return {
            "procesado": True,
            "origen": ORIGEN_NOMINA,
            "encabezado_id": enc_id,
            "bloques": list(motor.bloques.keys()),
            "documento_ct_id": principal,
            "documento_ct_ids": doc_ids,
        }

    @classmethod
    def _procesar_pos(
        cls,
        envelope: EventEnvelope,
        evento: EventoCola | None,
    ) -> dict[str, Any]:
        recibo_id = (envelope.payload or {}).get("documento_id")
        tipo_recibo_pos = (envelope.payload or {}).get("tipo_recibo_pos")
        if not recibo_id:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_022",
                _MSG_EVENTO_SIN_DOCUMENTO_ID,
            )
        if not tipo_recibo_pos:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_066",
                (
                    "El evento de contabilización POS no indica si es recibo "
                    "de ingreso o egreso. Vuelva a publicar el evento con "
                    "tipo_recibo_pos."
                ),
            )

        if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
            recibo = (
                PosReciboIngreso.objects.select_related(
                    "bodega",
                    "tercero",
                    "tercero__centro_costo",
                    "forma_de_pago",
                    "usuario",
                )
                .filter(pk=recibo_id)
                .first()
            )
            existente_qs = DocumentoCt.objects.filter(
                pos_recibo_ingreso_origen_id=recibo_id,
                anulado=False,
            )
            tipo_comprobante = _obtener_vinculado_pos_ingreso()
            error_tipo = (
                "No hay tipo de comprobante activo para recibos de ingreso POS. "
                "Configure Contabilidad → Tipos de comprobante."
            )
        elif tipo_recibo_pos == TIPO_RECIBO_POS_EGRESO:
            recibo = (
                PosReciboEgreso.objects.select_related(
                    "bodega",
                    "tercero",
                    "tercero__centro_costo",
                    "forma_de_pago",
                    "usuario",
                )
                .filter(pk=recibo_id)
                .first()
            )
            existente_qs = DocumentoCt.objects.filter(
                pos_recibo_egreso_origen_id=recibo_id,
                anulado=False,
            )
            tipo_comprobante = _obtener_vinculado_pos_egreso()
            error_tipo = (
                "No hay tipo de comprobante activo para recibos de egreso POS. "
                "Configure Contabilidad → Tipos de comprobante."
            )
        else:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_066",
                (
                    f"Tipo de recibo POS «{tipo_recibo_pos}» no reconocido. "
                    "Use ingreso o egreso."
                ),
            )

        if recibo is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_067",
                (
                    f"No se encontró el recibo POS (ID {recibo_id}). "
                    "Verifique que no haya sido eliminado."
                ),
            )

        existente = existente_qs.first()
        if existente is not None:
            cls._marcar_pos_recibo_interfazado(recibo)
            logger.info(
                "%s idempotente pos_recibo=%s documento_ct=%s",
                LOG_PREFIX,
                recibo.pk,
                existente.pk,
            )
            return {
                "procesado": True,
                "idempotente": True,
                "documento_ct_id": existente.pk,
            }

        if tipo_comprobante is None or not tipo_comprobante.activo:
            ref = (
                etiqueta_pos_recibo(recibo) if recibo else f"recibo POS ID {recibo_id}"
            )
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_068",
                f"Para {ref}: {error_tipo}",
            )

        user = cls._resolver_usuario_pos(recibo)
        lineas = MotorReglasPosV1.generar_lineas_por_tipo(recibo, tipo_recibo_pos)
        documento_ct = cls._crear_documento_ct_pos(
            user, recibo, tipo_comprobante, tipo_recibo_pos
        )

        obs_cabecera = documento_ct.observaciones or ""
        for linea in lineas:
            cls._adicionar_linea_contable(
                user,
                linea,
                documento_ct.pk,
                MotorReglasPosV1.linea_a_payload,
                origen="pos",
                observaciones_cabecera=obs_cabecera,
            )
        documento_ct.refresh_from_db()
        propagar_observaciones_cabecera_en_items_vacios(documento_ct)

        DocumentoCtService.cerrar_edicion(user, documento_ct.pk)
        cls._marcar_pos_recibo_interfazado(recibo)

        logger.info(
            "%s ok pos_recibo=%s tipo=%s documento_ct=%s evento_cola=%s",
            LOG_PREFIX,
            recibo.pk,
            tipo_recibo_pos,
            documento_ct.pk,
            getattr(evento, "pk", None),
        )
        return {
            "procesado": True,
            "documento_ct_id": documento_ct.pk,
            "lineas": len(lineas),
        }

    @classmethod
    def _crear_documento_ct_pos(
        cls,
        user,
        recibo,
        tipo_comprobante: TipoComprobante,
        tipo_recibo_pos: str,
    ) -> DocumentoCt:
        fecha = recibo.fecha
        prefijo = recibo.bodega.prefijo if recibo.bodega_id else ""
        payload = {
            "tipo_comprobante": tipo_comprobante.pk,
            "prefijo": prefijo,
            "numero_documento": recibo.numero,
            "anio": fecha.year,
            "mes": fecha.month,
            "dia": fecha.day,
            "tercero": recibo.tercero_id,
            "documento_externo": (
                f"{prefijo}-POS-{tipo_recibo_pos}-{recibo.numero}"[:50]
            ),
            "observaciones": (
                observaciones_cabecera_documento_ct(
                    etiqueta_origen=f"recibo POS {tipo_recibo_pos}",
                    prefijo=prefijo or "",
                    numero=recibo.numero,
                )
            )[:250],
        }
        documento_ct = DocumentoCtService.adicionar(user, payload)
        update_kwargs: dict[str, int] = {}
        if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
            update_kwargs["pos_recibo_ingreso_origen_id"] = recibo.pk
        else:
            update_kwargs["pos_recibo_egreso_origen_id"] = recibo.pk
        DocumentoCt.objects.filter(pk=documento_ct.pk).update(**update_kwargs)
        for key, value in update_kwargs.items():
            setattr(documento_ct, key, value)
        return documento_ct

    @classmethod
    def _crear_documento_ct(
        cls,
        user,
        documento: Documento,
        tipo_comprobante: TipoComprobante,
    ) -> DocumentoCt:
        fecha = documento.fecha
        payload = {
            "tipo_comprobante": tipo_comprobante.pk,
            "prefijo": documento.prefijo,
            "numero_documento": documento.numero_documento,
            "anio": fecha.year,
            "mes": fecha.month,
            "dia": fecha.day,
            "tercero": documento.tercero_id,
            "documento_externo": (
                f"{documento.prefijo}-{documento.numero_documento}"[:50]
            ),
            "observaciones": (
                observaciones_cabecera_documento_ct(
                    etiqueta_origen=f"documento {documento.tipo_de_documento.codigo}",
                    prefijo=documento.prefijo or "",
                    numero=documento.numero_documento,
                )
            )[:250],
        }
        documento_ct = DocumentoCtService.adicionar(user, payload)
        DocumentoCt.objects.filter(pk=documento_ct.pk).update(
            documento_inv_origen_id=documento.pk,
        )
        documento_ct.documento_inv_origen_id = documento.pk
        return documento_ct

    @staticmethod
    def _resolver_usuario(documento: Documento):
        user = documento.usuario
        if user is not None and getattr(user, "is_authenticated", False):
            if user.has_perm("contabilidad.add_documentoct"):
                return user
        fallback = (
            User.objects.filter(is_superuser=True, is_active=True)
            .order_by("id")
            .first()
        )
        if fallback is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_025",
                _MSG_SIN_USUARIO_DOCT_CT,
            )
        return fallback

    @staticmethod
    @staticmethod
    def _resolver_usuario_nomina(enc: NominaEncabezado, payload: dict):
        uid = payload.get("usuario_disparador_id")
        if uid:
            user = User.objects.filter(pk=uid, is_active=True).first()
            if user and user.has_perm("contabilidad.add_documentoct"):
                return user
        user = enc.liquidado_por
        if user is not None and getattr(user, "is_active", False):
            if user.has_perm("contabilidad.add_documentoct"):
                return user
        fallback = (
            User.objects.filter(is_superuser=True, is_active=True)
            .order_by("id")
            .first()
        )
        if fallback is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_025",
                _MSG_SIN_USUARIO_DOCT_CT,
            )
        return fallback

    @staticmethod
    def _resolver_usuario_recibo(recibo: ReciboCaja):
        user = recibo.usuario
        if user is not None and getattr(user, "is_authenticated", False):
            if user.has_perm("contabilidad.add_documentoct"):
                return user
        fallback = (
            User.objects.filter(is_superuser=True, is_active=True)
            .order_by("id")
            .first()
        )
        if fallback is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_025",
                _MSG_SIN_USUARIO_DOCT_CT,
            )
        return fallback

    @staticmethod
    def _resolver_usuario_egreso(egreso: EgresoPago):
        user = egreso.usuario
        if user is not None and getattr(user, "is_authenticated", False):
            if user.has_perm("contabilidad.add_documentoct"):
                return user
        fallback = (
            User.objects.filter(is_superuser=True, is_active=True)
            .order_by("id")
            .first()
        )
        if fallback is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_025",
                _MSG_SIN_USUARIO_DOCT_CT,
            )
        return fallback

    @staticmethod
    def _marcar_documento_interfazado(documento: Documento) -> None:
        Documento.objects.filter(pk=documento.pk).update(
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.INTERFAZADO,
        )

    @staticmethod
    def _marcar_recibo_interfazado(recibo: ReciboCaja) -> None:
        ReciboCaja.objects.filter(pk=recibo.pk).update(
            estado_interfaz_contabilidad=EstadoInterfazCxcChoices.INTERFAZADO,
        )

    @staticmethod
    def _marcar_egreso_interfazado(egreso: EgresoPago) -> None:
        EgresoPago.objects.filter(pk=egreso.pk).update(
            estado_interfaz_contabilidad=EstadoInterfazCxpChoices.INTERFAZADO,
        )

    @staticmethod
    def _marcar_pos_recibo_interfazado(recibo) -> None:
        type(recibo).objects.filter(pk=recibo.pk).update(
            estado_interfaz_contabilidad=EstadoInterfazPosChoices.INTERFAZADO,
        )

    @staticmethod
    def _resolver_usuario_pos(recibo):
        user = recibo.usuario
        if user is not None and getattr(user, "is_authenticated", False):
            if user.has_perm("contabilidad.add_documentoct"):
                return user
        fallback = (
            User.objects.filter(is_superuser=True, is_active=True)
            .order_by("id")
            .first()
        )
        if fallback is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_025",
                _MSG_SIN_USUARIO_DOCT_CT,
            )
        return fallback

    @classmethod
    def _registrar_fallo_regla(
        cls,
        envelope: EventEnvelope,
        evento: EventoCola | None,
        exc: ContabilizarDocumentoReglaError,
    ) -> None:
        documento_id = (envelope.payload or {}).get("documento_id")
        origen = (envelope.payload or {}).get("origen")
        # Preferir alias del worker (set_current_db_name): get_company_db_name
        # a veces falla en cola y dejaba el doc en EN_PROCESO con evento ERROR.
        db_alias = get_current_db_name() or get_company_db_name(envelope.tenant_id)
        if db_alias and documento_id:
            if origen == ORIGEN_CXC:
                ReciboCaja.objects.using(db_alias).filter(pk=documento_id).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazCxcChoices.PENDIENTE_CONTABILIDAD
                    ),
                )
            elif origen == ORIGEN_CXP:
                EgresoPago.objects.using(db_alias).filter(pk=documento_id).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazCxpChoices.PENDIENTE_CONTABILIDAD
                    ),
                )
            elif origen == ORIGEN_INVENTORY:
                Documento.objects.using(db_alias).filter(pk=documento_id).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
                    ),
                )
            elif origen == ORIGEN_NOMINA:
                NominaEncabezado.objects.using(db_alias).filter(pk=documento_id).update(
                    estado_interfaz_contabilidad=PENDIENTE_CONTABILIDAD,
                )
            elif origen == ORIGEN_POS:
                tipo_recibo_pos = (envelope.payload or {}).get("tipo_recibo_pos")
                if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
                    PosReciboIngreso.objects.using(db_alias).filter(
                        pk=documento_id
                    ).update(
                        estado_interfaz_contabilidad=(
                            EstadoInterfazPosChoices.PENDIENTE_CONTABILIDAD
                        ),
                    )
                elif tipo_recibo_pos == TIPO_RECIBO_POS_EGRESO:
                    PosReciboEgreso.objects.using(db_alias).filter(
                        pk=documento_id
                    ).update(
                        estado_interfaz_contabilidad=(
                            EstadoInterfazPosChoices.PENDIENTE_CONTABILIDAD
                        ),
                    )
        if evento is not None:
            EventOutboxService.marcar_error(
                evento.pk,
                texto_error_evento_cola(exc),
            )
        logger.warning(
            "%s fallo regla %s doc=%s corr=%s: %s",
            LOG_PREFIX,
            exc.code,
            documento_id,
            envelope.correlation_id,
            exc.message,
        )
        if documento_id and origen:
            payload = envelope.payload or {}
            notificar_pendiente_contabilidad(
                empresa_id=envelope.tenant_id,
                origen=origen,
                documento_id=documento_id,
                codigo_error=exc.code,
                mensaje_error=exc.message,
                db_alias=db_alias,
                usuario_disparador_id=payload.get("usuario_disparador_id"),
            )
