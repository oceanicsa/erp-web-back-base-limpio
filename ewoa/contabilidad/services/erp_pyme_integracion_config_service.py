"""
Configuración integración ERP Pyme — Configuración general → Contabilidad.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin

from django.conf import settings

from ewoa.contabilidad.constants.erp_pyme_integracion import ERP_PYME_URL_API_DEFAULT
from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
    ErpPymeIntegracionDatosInvalidosError,
    ErpPymeIntegracionPermissionError,
)
from ewoa.contabilidad.models.erp_pyme_integracion_config import (
    ErpPymeIntegracionConfig,
    ErpPymeTipoDocumentoHabilitado,
)
from ewoa.contabilidad.models.erp_pyme_webhook_index import ErpPymeWebhookIndex
from ewoa.contabilidad.services.erp_pyme_ipc_token_util import generar_ipc_token
from ewoa.inventory.models.tipo_documento import TipoDocumento

logger = logging.getLogger(__name__)

_PERMISOS_VIEW = (
    "core.view_configuraciongeneral",
    "contabilidad.view_plandecuentas",
)
_PERMISOS_CHANGE = (
    "core.change_configuraciongeneral",
    "contabilidad.change_plandecuentas",
)


class ErpPymeIntegracionConfigService:
    @staticmethod
    def _tiene_alguno(user, permisos: tuple[str, ...]) -> bool:
        return bool(
            user
            and user.is_authenticated
            and any(user.has_perm(permiso) for permiso in permisos)
        )

    @classmethod
    def usuario_puede_ver(cls, user) -> bool:
        return cls._tiene_alguno(user, _PERMISOS_VIEW)

    @classmethod
    def usuario_puede_modificar(cls, user) -> bool:
        return cls._tiene_alguno(user, _PERMISOS_CHANGE)

    @staticmethod
    def _validar_permiso(user, action: str) -> None:
        ok = (
            ErpPymeIntegracionConfigService.usuario_puede_ver(user)
            if action == "view"
            else ErpPymeIntegracionConfigService.usuario_puede_modificar(user)
        )
        if not ok:
            raise ErpPymeIntegracionPermissionError(
                action="ver" if action == "view" else "modificar"
            )

    @classmethod
    def _obtener_o_crear_config(cls) -> ErpPymeIntegracionConfig:
        config = ErpPymeIntegracionConfig.objects.order_by("-id").first()
        if config is None:
            config = ErpPymeIntegracionConfig.objects.create()
        return config

    @classmethod
    def obtener_config(cls, user) -> dict[str, Any]:
        cls._validar_permiso(user, "view")
        config = cls._obtener_o_crear_config()
        cls._sync_webhook_index(config)
        return {
            "message": "Configuración integración ERP Pyme",
            "data": cls._serializar_config(config),
        }

    @classmethod
    def guardar_config(cls, user, data: dict[str, Any]) -> dict[str, Any]:
        cls._validar_permiso(user, "change")
        cls._validar_datos(data)
        config = cls._obtener_o_crear_config()

        if "activo" in data:
            config.activo = bool(data.get("activo"))
        if "url_api" in data:
            config.url_api = (data.get("url_api") or "").strip()
        if "webhook_url" in data:
            pass  # URL fija desde API_PUBLIC_URL; no editable por tenant.
        if "recibos_caja_habilitado" in data:
            config.recibos_caja_habilitado = bool(data.get("recibos_caja_habilitado"))
        if "codigo_documento_oceanic" in data:
            config.codigo_documento_oceanic = (
                (data.get("codigo_documento_oceanic") or "").strip().upper()
            )
        if "patron_contable_oceanic" in data:
            config.patron_contable_oceanic = (
                (data.get("patron_contable_oceanic") or "").strip().upper()
            )

        token = (data.get("token") or "").strip()
        if token:
            config.establecer_token(token)

        ipc_token_generado = ""
        if config.activo and not config.tiene_ipc_token:
            ipc_token_generado = generar_ipc_token()
            config.establecer_ipc_token(ipc_token_generado)

        config.save()

        if "tipos_documento_ids" in data:
            cls._sincronizar_tipos_documento(
                config, data.get("tipos_documento_ids") or []
            )

        cls._sync_webhook_index(config)

        payload = cls._serializar_config(config)
        if ipc_token_generado:
            payload["ipc_token_generado"] = ipc_token_generado

        return {
            "message": "Configuración ERP Pyme guardada correctamente.",
            "data": payload,
        }

    @classmethod
    def generar_ipc_token_config(cls, user) -> dict[str, Any]:
        cls._validar_permiso(user, "change")
        config = cls._obtener_o_crear_config()
        nuevo = generar_ipc_token()
        config.establecer_ipc_token(nuevo)
        config.save(update_fields=["ipc_token_cifrado", "updated_at"])

        payload = cls._serializar_config(config)
        payload["ipc_token_generado"] = nuevo
        return {
            "message": (
                "Token IPC webhook generado. "
                "Cópielo en Oceanic (Pasarela_Token_Notificar_Entrega)."
            ),
            "data": payload,
        }

    @classmethod
    def _sync_webhook_index(cls, config: ErpPymeIntegracionConfig) -> None:
        from ewoa.core.middleware import get_current_empresa

        empresa = get_current_empresa()
        if empresa is None:
            logger.warning("[ERP_PYME] No hay empresa en contexto para índice webhook")
            return

        try:
            ErpPymeWebhookIndex.objects.using("default").update_or_create(
                empresa_id=empresa.id,
                defaults={"webhook_token": config.webhook_token},
            )
        except Exception:
            logger.exception(
                "[ERP_PYME] No se pudo sincronizar índice webhook. "
                "Ejecute migrate core 0020_erp_pyme_webhook_index"
            )

    @classmethod
    def _serializar_config(
        cls, config: ErpPymeIntegracionConfig | None
    ) -> dict[str, Any]:
        if config is None:
            return {
                "activo": False,
                "url_api": ERP_PYME_URL_API_DEFAULT,
                "webhook_url": cls._webhook_url_publica(None),
                "tiene_token": False,
                "tiene_ipc_token": False,
                "recibos_caja_habilitado": False,
                "codigo_documento_oceanic": "",
                "patron_contable_oceanic": "",
                "tipos_documento_habilitados": [],
                "tipos_documento_disponibles": cls._tipos_documento_disponibles(),
            }

        habilitados = list(
            config.tipos_documento_habilitados.select_related(
                "tipo_documento"
            ).order_by("tipo_documento__codigo")
        )
        return {
            "activo": config.activo,
            "url_api": config.url_api or ERP_PYME_URL_API_DEFAULT,
            "webhook_url": cls._webhook_url_publica(config),
            "tiene_token": config.tiene_token,
            "tiene_ipc_token": config.tiene_ipc_token,
            "recibos_caja_habilitado": config.recibos_caja_habilitado,
            "codigo_documento_oceanic": config.codigo_documento_oceanic,
            "patron_contable_oceanic": config.patron_contable_oceanic,
            "tipos_documento_habilitados": [
                cls._serializar_tipo(h.tipo_documento) for h in habilitados
            ],
            "tipos_documento_disponibles": cls._tipos_documento_disponibles(),
        }

    @staticmethod
    def _serializar_tipo(tipo: TipoDocumento) -> dict[str, Any]:
        return {
            "id": tipo.id,
            "codigo": tipo.codigo,
            "descripcion": tipo.descripcion,
        }

    @classmethod
    def _tipos_documento_disponibles(cls) -> list[dict[str, Any]]:
        tipos = TipoDocumento.objects.filter(activo=True).order_by("codigo")
        return [cls._serializar_tipo(t) for t in tipos]

    @classmethod
    def _sincronizar_tipos_documento(
        cls, config: ErpPymeIntegracionConfig, ids_raw
    ) -> None:
        ids: set[int] = set()
        for raw in ids_raw:
            try:
                ids.add(int(raw))
            except (TypeError, ValueError) as exc:
                raise ErpPymeIntegracionDatosInvalidosError(
                    "tipos_documento_ids debe contener IDs numéricos.",
                    field="tipos_documento_ids",
                ) from exc

        if ids:
            existentes = set(
                TipoDocumento.objects.filter(pk__in=ids, activo=True).values_list(
                    "pk", flat=True
                )
            )
            faltantes = ids - existentes
            if faltantes:
                raise ErpPymeIntegracionDatosInvalidosError(
                    f"Tipos de documento no válidos: {sorted(faltantes)}",
                    field="tipos_documento_ids",
                )

        actuales = set(
            config.tipos_documento_habilitados.values_list(
                "tipo_documento_id", flat=True
            )
        )
        eliminar = actuales - ids
        agregar = ids - actuales
        if eliminar:
            config.tipos_documento_habilitados.filter(
                tipo_documento_id__in=eliminar
            ).delete()
        for tipo_id in agregar:
            ErpPymeTipoDocumentoHabilitado.objects.create(
                config=config,
                tipo_documento_id=tipo_id,
            )

    @staticmethod
    def _validar_datos(data: dict[str, Any]) -> None:
        if data.get("activo"):
            url_api = (data.get("url_api") or "").strip()
            if not url_api:
                raise ErpPymeIntegracionDatosInvalidosError(
                    "La URL API es requerida cuando la integración está activa.",
                    field="url_api",
                )

    @classmethod
    def _webhook_url_publica(cls, config: ErpPymeIntegracionConfig | None) -> str:
        base = getattr(settings, "API_PUBLIC_URL", "") or ""
        base = base.rstrip("/")
        if not base:
            return ""
        if config is None or not config.webhook_token:
            return urljoin(base + "/", "contabilidad/erp-pyme/webhook/{token}/")
        return urljoin(
            base + "/",
            f"contabilidad/erp-pyme/webhook/{config.webhook_token}/",
        )

    @classmethod
    def obtener_config_operativa(cls) -> ErpPymeIntegracionConfig | None:
        config = ErpPymeIntegracionConfig.objects.order_by("-id").first()
        if config is None or not config.activo:
            return None
        if not config.url_api or not config.tiene_token:
            return None
        return config

    @classmethod
    def tipo_documento_habilitado(
        cls, config: ErpPymeIntegracionConfig, tipo_documento_id: int
    ) -> bool:
        return config.tipos_documento_habilitados.filter(
            tipo_documento_id=tipo_documento_id
        ).exists()
