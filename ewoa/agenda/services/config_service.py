from __future__ import annotations

import logging
import uuid

from django.db import ProgrammingError, transaction

from ewoa.agenda.models import AgendaConfig, AgendaPublicTokenIndex
from ewoa.core.models.suscriptor import SuscriptorEmpresa

logger = logging.getLogger(__name__)


class AgendaConfigService:
    @classmethod
    def get_or_create(cls) -> AgendaConfig:
        config, _ = AgendaConfig.objects.get_or_create(pk=1)
        if not config.token_reserva_publico:
            config.token_reserva_publico = uuid.uuid4().hex
            config.save(update_fields=["token_reserva_publico"])
        return config

    @classmethod
    def sync_token_index(cls, empresa_id: int) -> None:
        config = cls.get_or_create()
        empresa = (
            SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).first()
        )
        if not empresa:
            return
        token = str(config.token_reserva_publico)
        try:
            with transaction.atomic(using="default"):
                AgendaPublicTokenIndex.objects.using("default").update_or_create(
                    empresa_id=empresa_id,
                    defaults={
                        "token": token,
                        "is_active": True,
                    },
                )
        except ProgrammingError:
            logger.warning(
                "Tabla agenda_public_token_index ausente en catálogo (default). "
                "Ejecute migrate en admin (core.0109) o migrate_empresa en ERP.",
            )

    @classmethod
    def ensure_token_index_for_request(cls) -> None:
        from ewoa.core.middleware import get_current_empresa

        empresa = get_current_empresa()
        if empresa and empresa.id:
            cls.sync_token_index(empresa.id)

    @classmethod
    def config_dict(cls, config: AgendaConfig, user=None) -> dict:
        from ewoa.agenda.services.sede_service import AgendaSedeService

        bodega_usuario = None
        if user is not None and getattr(user, "is_authenticated", False):
            bodega_usuario = getattr(user, "bodega_id", None)

        return {
            "facturar_desde_agenda": config.facturar_desde_agenda,
            "tipo_documento_id": config.tipo_documento_id,
            "pedir_profesional": config.pedir_profesional,
            "cupos_simultaneos": config.cupos_simultaneos,
            "antelacion_reserva_horas": config.antelacion_reserva_horas,
            "antelacion_cancelar_horas": config.antelacion_cancelar_horas,
            "antelacion_reprogramar_horas": config.antelacion_reprogramar_horas,
            "token_reserva_publico": str(config.token_reserva_publico),
            "nombre_negocio_link": config.nombre_negocio_link,
            "bodega_defecto_usuario_id": bodega_usuario,
            "bodegas_resumen": AgendaSedeService.listar(solo_activas=True),
            "sedes_resumen": AgendaSedeService.listar(solo_activas=True),
            "vendedores_por_bodega": [
                {
                    "bodega_id": row["bodega_id"],
                    "vendedor_ids": [
                        v["id"]
                        for v in AgendaSedeService.vendedores_por_bodega(
                            row["bodega_id"]
                        )
                    ],
                }
                for row in AgendaSedeService.listar(solo_activas=True)
            ],
            "vendedores_por_sede": [
                {
                    "sede_id": row["bodega_id"],
                    "bodega_id": row["bodega_id"],
                    "vendedor_ids": [
                        v["id"]
                        for v in AgendaSedeService.vendedores_por_bodega(
                            row["bodega_id"]
                        )
                    ],
                }
                for row in AgendaSedeService.listar(solo_activas=True)
            ],
        }

    @classmethod
    @transaction.atomic
    def actualizar(cls, data: dict) -> AgendaConfig:
        from ewoa.agenda.services.sede_service import AgendaSedeService

        config = cls.get_or_create()
        campos = (
            "facturar_desde_agenda",
            "tipo_documento_id",
            "pedir_profesional",
            "cupos_simultaneos",
            "antelacion_reserva_horas",
            "antelacion_cancelar_horas",
            "antelacion_reprogramar_horas",
            "nombre_negocio_link",
        )
        for nombre in campos:
            if nombre in data:
                setattr(config, nombre, data[nombre])
        config.save()
        AgendaSedeService.sync_vendedores_config(
            data.get("vendedores_por_bodega") or data.get("vendedores_por_sede")
        )
        if config.pedir_profesional:
            cls._validar_profesionales_por_bodega_activa()
        from ewoa.core.middleware import get_current_empresa

        empresa = get_current_empresa()
        if empresa:
            cls.sync_token_index(empresa.id)
        return config

    @classmethod
    def _validar_profesionales_por_bodega_activa(cls) -> None:
        from ewoa.agenda.errors.errores_agenda import AgendaConfigVendedoresBodegaError
        from ewoa.agenda.models import AgendaBodegaConfig, AgendaVendedorBodega

        for row in AgendaBodegaConfig.objects.filter(
            activa=True, bodega__activo=True
        ).select_related("bodega"):
            bid = row.bodega_id
            tiene = AgendaVendedorBodega.objects.filter(
                bodega_id=bid, activo=True
            ).exists()
            if not tiene:
                nombre = (row.bodega.descripcion or "").strip() or f"#{bid}"
                raise AgendaConfigVendedoresBodegaError(
                    bodega_nombre=nombre, bodega_id=bid
                )

    @classmethod
    def link_reservas(cls, request) -> dict:
        config = cls.get_or_create()
        token = str(config.token_reserva_publico)
        path = f"/reservar/{token}"
        url = request.build_absolute_uri(path) if request else path
        return {
            "url_publica": url,
            "token": token,
            "copiar_texto": url,
        }

    @classmethod
    @transaction.atomic
    def regenerar_token(cls) -> AgendaConfig:
        from ewoa.core.middleware import get_current_empresa

        config = cls.get_or_create()
        config.token_reserva_publico = uuid.uuid4().hex
        config.save(update_fields=["token_reserva_publico"])
        empresa = get_current_empresa()
        if empresa:
            cls.sync_token_index(empresa.id)
        return config
