"""
Orquestación de envíos inmediatos a ERP Pyme.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from django.db import transaction
from django.utils import timezone

from ewoa.contabilidad.constants.erp_pyme_integracion import (
    EN_PROCESO,
    ENVIADO_OK,
    ERROR_ENVIO,
    ESTADOS_NO_REENVIO,
    ORIGEN_CXC,
    ORIGEN_INVENTORY,
    PENDIENTE_ENVIO,
)
from ewoa.contabilidad.models.erp_pyme_envio import ErpPymeEnvio
from ewoa.contabilidad.services.erp_pyme_api_client import (
    ErpPymeApiClient,
    ErpPymeApiError,
)
from ewoa.contabilidad.services.erp_pyme_integracion_config_service import (
    ErpPymeIntegracionConfigService,
)
from ewoa.contabilidad.services.erp_pyme_payload_builder import ErpPymePayloadBuilder
from ewoa.core.tenant_transaction import (
    atomic_tenant,
    atomic_tenant_from_context,
    resolve_tenant_db_alias,
)
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices

logger = logging.getLogger(__name__)
LOG_PREFIX = "[ERP_PYME]"


class ErpPymeEnvioService:
    """
    Envía documentos a ERP Pyme tras emisión y registra historial.
    """

    @staticmethod
    def _resultado_payload_invalido(exc: ValueError) -> dict[str, Any]:
        solucion = (getattr(exc, "solution", None) or "").strip()
        return {
            "aplica": True,
            "enviado": False,
            "motivo": "payload_invalido",
            "error": str(exc),
            "solucion": solucion,
        }

    @classmethod
    def documento_inventario_enviado_ok(cls, documento_id: int) -> bool:
        return ErpPymeEnvio.objects.filter(
            origen=ORIGEN_INVENTORY,
            documento_id=documento_id,
            estado=ENVIADO_OK,
        ).exists()

    @classmethod
    def documento_ya_en_pasarela(
        cls, documento_id: int, origen: str = ORIGEN_INVENTORY
    ) -> bool:
        return ErpPymeEnvio.objects.filter(
            origen=origen,
            documento_id=documento_id,
            estado__in=ESTADOS_NO_REENVIO,
        ).exists()

    @classmethod
    def recibo_caja_enviado_ok(cls, recibo_id: int) -> bool:
        return ErpPymeEnvio.objects.filter(
            origen=ORIGEN_CXC,
            documento_id=recibo_id,
            estado=ENVIADO_OK,
        ).exists()

    @classmethod
    def enviar_documento_inventario_si_aplica(
        cls, user, documento: Documento
    ) -> dict[str, Any]:
        config = ErpPymeIntegracionConfigService.obtener_config_operativa()
        if config is None:
            return {"aplica": False, "enviado": False, "motivo": "integracion_inactiva"}

        tipo_id = documento.tipo_de_documento_id
        if not ErpPymeIntegracionConfigService.tipo_documento_habilitado(
            config, tipo_id
        ):
            return {"aplica": False, "enviado": False, "motivo": "tipo_no_habilitado"}

        if documento.anulado:
            return {"aplica": False, "enviado": False, "motivo": "documento_anulado"}

        if documento.estado_edicion != EstadoEdicionChoices.EDICION_CERRADA:
            return {"aplica": False, "enviado": False, "motivo": "documento_no_emitido"}

        if cls.documento_ya_en_pasarela(documento.id):
            return {"aplica": False, "enviado": False, "motivo": "ya_enviado"}

        try:
            sistext_doc = ErpPymePayloadBuilder.documento_inventario_sistext(
                documento, config=config
            )
        except ValueError as exc:
            return cls._resultado_payload_invalido(exc)

        return cls._enviar(
            config=config,
            origen=ORIGEN_INVENTORY,
            documento_id=documento.id,
            prefijo=documento.prefijo,
            numero=str(documento.numero_documento),
            tipo_codigo=documento.tipo_de_documento.codigo,
            tipo_descripcion=documento.tipo_de_documento.descripcion,
            sistext_documento=sistext_doc,
        )

    @classmethod
    def enviar_recibo_caja_si_aplica(cls, user, recibo: ReciboCaja) -> dict[str, Any]:
        return {"aplica": False, "enviado": False, "motivo": "recibos_no_soportado_v1"}

    @classmethod
    def _enviar(
        cls,
        *,
        config,
        origen: str,
        documento_id: int,
        prefijo: str,
        numero: str,
        tipo_codigo: str,
        tipo_descripcion: str,
        sistext_documento: dict[str, Any],
        envio_existente: ErpPymeEnvio | None = None,
    ) -> dict[str, Any]:
        with transaction.atomic(using=resolve_tenant_db_alias()):
            if envio_existente is None:
                if ErpPymeEnvio.objects.filter(
                    origen=origen,
                    documento_id=documento_id,
                    estado__in=ESTADOS_NO_REENVIO,
                ).exists():
                    return {"aplica": True, "enviado": False, "motivo": "ya_enviado"}
                envio = ErpPymeEnvio.objects.create(
                    origen=origen,
                    documento_id=documento_id,
                    prefijo=prefijo or "",
                    numero_documento=numero or "",
                    tipo_documento_codigo=tipo_codigo or "",
                    tipo_documento_descripcion=tipo_descripcion or "",
                    estado=PENDIENTE_ENVIO,
                )
            else:
                envio = (
                    ErpPymeEnvio.objects.select_for_update()
                    .filter(pk=envio_existente.pk)
                    .first()
                )
                if envio is None or envio.estado != ERROR_ENVIO:
                    return {
                        "aplica": True,
                        "enviado": False,
                        "reintentado": False,
                        "motivo": "estado_no_reintentable",
                    }
                envio.estado = PENDIENTE_ENVIO
                envio.mensaje = ""
                envio.save(update_fields=["estado", "mensaje", "updated_at"])

        nit_empresa = ErpPymePayloadBuilder.nit_empresa()
        if not nit_empresa:
            envio.estado = ERROR_ENVIO
            envio.mensaje = "No se pudo resolver el NIT de la empresa."
            envio.save(update_fields=["estado", "mensaje", "updated_at"])
            result = {
                "aplica": True,
                "enviado": False,
                "envio_id": envio.id,
                "estado": ERROR_ENVIO,
                "error": envio.mensaje,
            }
            if envio_existente is not None:
                result["reintentado"] = False
            return result

        cliente = ErpPymeApiClient(
            url_api=config.url_api,
            token=config.obtener_token(),
            nit_empresa=nit_empresa,
        )

        if origen == ORIGEN_INVENTORY:
            sistext_documento = ErpPymePayloadBuilder.inyectar_cufe_en_payload_desde_bd(
                sistext_documento, documento_id
            )

        logger.info(
            "%s payload origen=%s doc=%s tipo=%s: %s",
            LOG_PREFIX,
            origen,
            documento_id,
            sistext_documento.get("tipo_documento"),
            json.dumps(sistext_documento, ensure_ascii=False, default=str),
        )

        envio.payload_envio = sistext_documento
        envio.save(update_fields=["payload_envio", "updated_at"])

        try:
            respuesta = cliente.enviar_documentos([sistext_documento])
            uuid_pasarela = ErpPymeApiClient.extraer_uuid(respuesta)
            envio.uuid_pasarela = uuid_pasarela
            envio.respuesta_api = respuesta
            envio.estado = EN_PROCESO
            envio.mensaje = (
                respuesta.get("mensaje")
                or respuesta.get("message")
                or "Documento registrado en pasarela ERP Pyme."
            )
            envio.save(
                update_fields=[
                    "uuid_pasarela",
                    "respuesta_api",
                    "estado",
                    "mensaje",
                    "updated_at",
                ]
            )
            logger.info(
                "%s enviado origen=%s doc=%s uuid=%s",
                LOG_PREFIX,
                origen,
                documento_id,
                uuid_pasarela,
            )
            result = {
                "aplica": True,
                "enviado": True,
                "envio_id": envio.id,
                "uuid_pasarela": envio.uuid_pasarela,
                "estado": envio.estado,
            }
            if envio_existente is not None:
                result["reintentado"] = True
            return result
        except ErpPymeApiError as exc:
            envio.estado = ERROR_ENVIO
            envio.mensaje = str(exc)
            firma_dbg = cls._firma_debug_envio(sistext_documento, nit_empresa, config)
            envio.respuesta_api = {
                "error": str(exc),
                "payload": exc.payload or {},
                "firma_debug": firma_dbg,
            }
            envio.save(
                update_fields=["estado", "mensaje", "respuesta_api", "updated_at"]
            )
            if "firma" in str(exc).lower():
                logger.warning(
                    "%s firma_debug origen=%s doc=%s %s",
                    LOG_PREFIX,
                    origen,
                    documento_id,
                    json.dumps(firma_dbg, ensure_ascii=False),
                )
            logger.warning(
                "%s error origen=%s doc=%s msg=%s",
                LOG_PREFIX,
                origen,
                documento_id,
                exc,
            )
            result = {
                "aplica": True,
                "enviado": False,
                "envio_id": envio.id,
                "estado": ERROR_ENVIO,
                "error": str(exc),
            }
            if envio_existente is not None:
                result["reintentado"] = False
            return result

    @staticmethod
    def _firma_debug_envio(
        sistext_documento: dict[str, Any],
        nit_empresa: str,
        config,
    ) -> dict[str, Any]:
        from ewoa.contabilidad.services.erp_pyme_firma_util import (
            digesto_cuerpo_firma,
            generar_firma_oc,
            preparar_post_sistext,
        )

        token = (config.obtener_token() if config else "") or ""
        body_bytes, headers = preparar_post_sistext(
            nit_empresa,
            [sistext_documento],
            token,
        )
        preview = body_bytes.decode("utf-8", errors="replace")
        if len(preview) > 4000:
            preview = preview[:4000] + "…"
        return {
            "nit_x_oc_empresa": headers.get("X-OC-Empresa"),
            "x_oc_firma": headers.get("X-OC-Firma"),
            "body_bytes": len(body_bytes),
            "body_sha256": digesto_cuerpo_firma(body_bytes),
            "firma_recalculada": generar_firma_oc(body_bytes, token),
            "headers_envio": {
                k: headers.get(k)
                for k in (
                    "X-OC-Empresa",
                    "X-OC-Firma",
                    "Content-Type",
                    "Accept",
                )
            },
            "body_json_compacto": preview,
        }

    @classmethod
    @atomic_tenant_from_context
    def procesar_notificacion_webhook(cls, data: dict[str, Any]) -> dict[str, Any]:
        uuid_pasarela = str(
            data.get("uuid") or data.get("uuid_pasarela") or data.get("id") or ""
        ).strip()
        if not uuid_pasarela:
            return {"procesado": False, "motivo": "uuid_requerido"}

        envio = (
            ErpPymeEnvio.objects.select_for_update()
            .filter(uuid_pasarela=uuid_pasarela)
            .order_by("-id")
            .first()
        )
        if envio is None:
            return {"procesado": False, "motivo": "envio_no_encontrado"}

        resultado_raw = (data.get("resultado") or "").strip().lower()
        if not resultado_raw:
            return {"procesado": False, "motivo": "resultado_requerido"}

        if resultado_raw not in {"ok", "error"}:
            return {"procesado": False, "motivo": "resultado_invalido"}

        if envio.estado == ENVIADO_OK and resultado_raw == "error":
            return {"procesado": False, "motivo": "no_revertir_ok"}

        nit_payload = str(data.get("nit") or "").strip()
        nit_tenant = ErpPymePayloadBuilder.nit_empresa()
        if nit_payload and nit_tenant and nit_payload != nit_tenant:
            return {"procesado": False, "motivo": "nit_no_coincide"}

        if resultado_raw == "ok":
            envio.estado = ENVIADO_OK
            envio.mensaje = (
                data.get("mensaje")
                or data.get("message")
                or "Documento contabilizado en ERP Pyme."
            )
        else:
            envio.estado = ERROR_ENVIO
            envio.mensaje = (
                data.get("error")
                or data.get("mensaje")
                or data.get("message")
                or "Error al procesar documento en ERP Pyme."
            )

        numero_oceanic = (data.get("numero_documento") or "").strip()
        if numero_oceanic:
            envio.numero_documento_oceanic = numero_oceanic

        documento_id_oceanic = data.get("documento_id")
        if documento_id_oceanic not in (None, ""):
            try:
                envio.documento_id_oceanic = int(documento_id_oceanic)
            except (TypeError, ValueError):
                pass

        update_fields = [
            "estado",
            "mensaje",
            "respuesta_api",
            "updated_at",
            "numero_documento_oceanic",
            "documento_id_oceanic",
        ]
        envio.respuesta_api = {**(envio.respuesta_api or {}), "webhook": data}
        envio.updated_at = timezone.now()
        envio.save(update_fields=update_fields)

        return {
            "procesado": True,
            "envio_id": envio.id,
            "estado": envio.estado,
        }

    @classmethod
    @atomic_tenant
    def reintentar_envio(cls, user, envio_id: int) -> dict[str, Any]:
        ErpPymeIntegracionConfigService._validar_permiso(user, "change")
        envio = ErpPymeEnvio.objects.filter(pk=envio_id).first()
        if envio is None:
            from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
                ErpPymeEnvioNoEncontradoError,
            )

            raise ErpPymeEnvioNoEncontradoError()

        if envio.estado != ERROR_ENVIO:
            motivo = (
                "ya_enviado_ok"
                if envio.estado == ENVIADO_OK
                else "estado_no_reintentable"
            )
            return {"reintentado": False, "motivo": motivo}

        config = ErpPymeIntegracionConfigService.obtener_config_operativa()
        if config is None:
            from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
                ErpPymeIntegracionNoConfiguradaError,
            )

            raise ErpPymeIntegracionNoConfiguradaError()

        if envio.origen == ORIGEN_INVENTORY:
            documento = (
                Documento.objects.select_related("tipo_de_documento")
                .filter(pk=envio.documento_id)
                .first()
            )
            if documento is None:
                raise ErpPymeEnvioNoEncontradoError()
            try:
                sistext_doc = ErpPymePayloadBuilder.documento_inventario_sistext(
                    documento, config=config
                )
            except ValueError as exc:
                payload_err = cls._resultado_payload_invalido(exc)
                return {
                    "reintentado": False,
                    "motivo": payload_err.get("motivo"),
                    "error": payload_err.get("error"),
                    "solucion": payload_err.get("solucion"),
                }
            return cls._enviar(
                config=config,
                origen=ORIGEN_INVENTORY,
                documento_id=documento.id,
                prefijo=documento.prefijo,
                numero=str(documento.numero_documento),
                tipo_codigo=documento.tipo_de_documento.codigo,
                tipo_descripcion=documento.tipo_de_documento.descripcion,
                sistext_documento=sistext_doc,
                envio_existente=envio,
            )

        recibo = ReciboCaja.objects.filter(pk=envio.documento_id).first()
        if recibo is None:
            raise ErpPymeEnvioNoEncontradoError()
        return cls.enviar_recibo_caja_si_aplica(user, recibo)

    @classmethod
    def consultar_estado_envio(cls, user, envio_id: int) -> dict[str, Any]:
        """
        Consulta pasarela Oceanic por UUID y actualiza historial si aplica.
        """
        ErpPymeIntegracionConfigService._validar_permiso(user, "view")
        envio = ErpPymeEnvio.objects.filter(pk=envio_id).first()
        if envio is None:
            from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
                ErpPymeEnvioNoEncontradoError,
            )

            raise ErpPymeEnvioNoEncontradoError()

        if not envio.uuid_pasarela:
            return {
                "consultado": False,
                "motivo": "sin_uuid",
                "envio_id": envio.id,
                "estado": envio.estado,
            }

        config = ErpPymeIntegracionConfigService.obtener_config_operativa()
        if config is None:
            from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
                ErpPymeIntegracionNoConfiguradaError,
            )

            raise ErpPymeIntegracionNoConfiguradaError()

        nit_empresa = ErpPymePayloadBuilder.nit_empresa()
        cliente = ErpPymeApiClient(
            url_api=config.url_api,
            token=config.obtener_token(),
            nit_empresa=nit_empresa,
        )

        try:
            respuesta = cliente.consultar_documento(envio.uuid_pasarela)
        except ErpPymeApiError as exc:
            return {
                "consultado": False,
                "envio_id": envio.id,
                "estado": envio.estado,
                "error": str(exc),
            }

        codigo = str(respuesta.get("codigo", "")).strip()
        mensaje = str(respuesta.get("mensaje", "")).strip()
        update_fields = ["respuesta_api", "mensaje", "updated_at"]
        envio.respuesta_api = {**(envio.respuesta_api or {}), "consulta": respuesta}
        envio.mensaje = mensaje or envio.mensaje

        if codigo == "0" and "id" in respuesta:
            envio.estado = ENVIADO_OK
            update_fields.append("estado")
        elif codigo == "9" and "proceso con error" in mensaje.lower():
            envio.estado = ERROR_ENVIO
            update_fields.append("estado")

        envio.updated_at = timezone.now()
        envio.save(update_fields=update_fields)

        return {
            "consultado": True,
            "envio_id": envio.id,
            "estado": envio.estado,
            "respuesta": respuesta,
        }
