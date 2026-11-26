from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from django.contrib.auth.models import AbstractUser
from django.db import close_old_connections, connections, transaction
from django.db.utils import InterfaceError, OperationalError

from ewoa.agenda.constants import (
    CITA_ESTADOS_ACTIVOS,
    CITA_ESTADOS_TERMINALES,
    CitaEstadoChoices,
    CitaOrigenChoices,
)
from ewoa.agenda.errors.errores_agenda import (
    AgendaAntelacionError,
    AgendaCitaNoEncontradaError,
    AgendaCitaTerminalError,
    AgendaConflictoConcurrenciaError,
    AgendaGestionTokenInvalidoError,
    AgendaNoAsistioAntesInicioError,
    AgendaServicioNoAgendableError,
)
from ewoa.agenda.models import AgendaConfig, AgendaServicioConfig, Cita
from ewoa.agenda.services.agenda_correo_notificacion_service import (
    AgendaCorreoNotificacionService,
)
from ewoa.agenda.services.catalog_sync import (
    activar_agenda_recordatorios_cron_desde_uso,
)
from ewoa.agenda.services.codigo_service import AgendaCodigoService
from ewoa.agenda.services.config_service import AgendaConfigService
from ewoa.agenda.services.disponibilidad_service import AgendaDisponibilidadService
from ewoa.agenda.services.tercero_agenda_service import AgendaTerceroService
from ewoa.agenda.services.time_utils import now_bogota, tz_bogota
from ewoa.agenda.services.ws_service import (
    enviar_agenda_event_empresa,
    enviar_slot_conflicto_usuario,
)
from ewoa.core.middleware import get_current_empresa
from ewoa.core.tenant_transaction import (
    ensure_tenant_and_catalog_connections,
    ensure_tenant_db_connection,
    resolve_tenant_db_alias,
)


class AgendaCitaService:  # pylint: disable=too-many-arguments,too-many-locals
    @classmethod
    def _config(cls) -> AgendaConfig:
        return AgendaConfigService.get_or_create()

    @classmethod
    def listar(cls, params) -> Any:
        from datetime import date

        qs = (
            Cita.objects.select_related("producto")
            .prefetch_related("producto__producto_precio")
            .order_by("inicio")
        )
        from ewoa.agenda.utils import bodega_id_desde_params

        bid = bodega_id_desde_params(params)
        if bid is not None:
            qs = qs.filter(bodega_id=bid)
        if params.get("vendedor_id"):
            qs = qs.filter(vendedor_id=int(params["vendedor_id"]))
        if params.get("estado"):
            qs = qs.filter(estado=params["estado"])
        if params.get("fecha_desde"):
            qs = qs.filter(inicio__date__gte=date.fromisoformat(params["fecha_desde"]))
        if params.get("fecha_hasta"):
            qs = qs.filter(inicio__date__lte=date.fromisoformat(params["fecha_hasta"]))
        return qs

    @classmethod
    def _validar_antelacion_reserva(
        cls, config: AgendaConfig, inicio: datetime
    ) -> None:
        limite = now_bogota() + timedelta(hours=config.antelacion_reserva_horas)
        if inicio < limite:
            raise AgendaAntelacionError()

    @classmethod
    def _calcular_fin(cls, producto_id: int, inicio: datetime) -> datetime:
        try:
            cfg = AgendaServicioConfig.objects.get(producto_id=producto_id)
        except AgendaServicioConfig.DoesNotExist:
            raise AgendaServicioNoAgendableError() from None
        if not cfg.agendable or cfg.duracion_minutos <= 0:
            raise AgendaServicioNoAgendableError()
        return inicio + timedelta(minutes=cfg.duracion_minutos)

    @classmethod
    def _cita_o_error(
        cls, cita_id: int, *, select_related: tuple[str, ...] = ()
    ) -> Cita:
        qs = Cita.objects
        if select_related:
            qs = qs.select_related(*select_related)
        try:
            return qs.get(pk=cita_id)
        except Cita.DoesNotExist:
            raise AgendaCitaNoEncontradaError() from None

    @classmethod
    def _cita_locked(cls, cita_id: int) -> Cita:
        try:
            return Cita.objects.select_for_update().get(pk=cita_id)
        except Cita.DoesNotExist:
            raise AgendaCitaNoEncontradaError() from None

    @classmethod
    def _assert_no_terminal(cls, cita: Cita) -> None:
        if cita.estado in CITA_ESTADOS_TERMINALES:
            raise AgendaCitaTerminalError()

    @classmethod
    def _bloquear_y_validar_slot(  # pylint: disable=too-many-arguments
        cls,
        *,
        config: AgendaConfig,
        bodega_id: int,
        producto_id: int,
        inicio: datetime,
        fin: datetime,
        vendedor_id: Optional[int],
        excluir_cita_id: Optional[int] = None,
    ) -> None:
        AgendaDisponibilidadService.validar_inicio_para_reserva(
            bodega_id=bodega_id,
            producto_id=producto_id,
            inicio=inicio,
            fin=fin,
            vendedor_id=vendedor_id,
            excluir_cita_id=excluir_cita_id,
        )
        qs = Cita.objects.select_for_update().filter(
            bodega_id=bodega_id,
            estado__in=CITA_ESTADOS_ACTIVOS,
            inicio__lt=fin,
            fin__gt=inicio,
        )
        if excluir_cita_id:
            qs = qs.exclude(pk=excluir_cita_id)
        citas = list(qs)
        ok = AgendaDisponibilidadService.slot_disponible(
            config=config,
            bodega_id=bodega_id,
            inicio=inicio,
            fin=fin,
            vendedor_id=vendedor_id,
            citas=citas,
        )
        if not ok:
            raise AgendaConflictoConcurrenciaError()

    @staticmethod
    def _es_error_conexion_cerrada(exc: BaseException) -> bool:
        if isinstance(exc, InterfaceError):
            return True
        if isinstance(exc, OperationalError):
            return "connection already closed" in str(exc).lower()
        return False

    @classmethod
    def _crear_cita_en_transaccion(  # pylint: disable=too-many-arguments,too-many-locals  # noqa: E501
        cls,
        *,
        db_alias: str,
        config: AgendaConfig,
        producto_id: int,
        bodega_id: int,
        inicio: datetime,
        fin: datetime,
        vendedor_id: Optional[int],
        origen: str,
        payload_cliente: Dict[str, Any],
        cliente_data: Dict[str, Any],
        nota: str,
        user: Optional[AbstractUser],
    ) -> tuple[Cita, Any, str]:
        db_alias = ensure_tenant_db_connection(user)
        ensure_tenant_and_catalog_connections(user)
        actor = AgendaTerceroService.actor_para_crear(user)
        with transaction.atomic(using=db_alias):
            tercero = AgendaTerceroService.resolver_desde_formulario(
                payload_cliente, user=user, actor=actor
            )
            documento_identidad = str(
                cliente_data.get("documento_identidad") or tercero.identificacion or ""
            ).strip()
            celular = str(cliente_data.get("celular") or "").strip()
            cls._bloquear_y_validar_slot(
                config=config,
                bodega_id=bodega_id,
                producto_id=producto_id,
                inicio=inicio,
                fin=fin,
                vendedor_id=vendedor_id,
            )
            cita = Cita.objects.create(
                codigo=AgendaCodigoService.siguiente_codigo(),
                bodega_id=bodega_id,
                vendedor_id=vendedor_id,
                producto_id=producto_id,
                tercero=tercero,
                documento_identidad=documento_identidad.strip(),
                celular=celular.strip(),
                nota=(nota or "").strip(),
                inicio=inicio,
                fin=fin,
                origen=origen,
                gestion_token=Cita.nuevo_gestion_token(),
            )
        return cita, tercero, documento_identidad

    @classmethod
    def crear(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        *,
        producto_id: int,
        bodega_id: Optional[int] = None,
        sede_id: Optional[int] = None,
        inicio: datetime,
        vendedor_id: Optional[int] = None,
        nota: str = "",
        origen: str = CitaOrigenChoices.AGENDA,
        user: Optional[AbstractUser] = None,
        **cliente_data: Any,
    ) -> Dict[str, Any]:
        if bodega_id is None:
            bodega_id = sede_id
        if bodega_id is None:
            bodega_id = cliente_data.get("bodega_id") or cliente_data.get("sede_id")
        bodega_id = int(bodega_id)
        config = cls._config()
        if config.pedir_profesional and not vendedor_id:
            from ewoa.agenda.errors.errores_agenda import (
                AgendaProfesionalRequeridoError,
            )

            raise AgendaProfesionalRequeridoError()
        cls._validar_antelacion_reserva(config, inicio)
        fin = cls._calcular_fin(producto_id, inicio)
        if inicio.tzinfo is None:
            inicio = inicio.replace(tzinfo=tz_bogota())
            fin = fin.replace(tzinfo=tz_bogota())

        payload_cliente = {
            k: v
            for k, v in cliente_data.items()
            if k
            not in (
                "producto_id",
                "bodega_id",
                "sede_id",
                "inicio",
                "vendedor_id",
                "nota",
                "origen",
                "user",
            )
        }
        empresa = get_current_empresa()
        trans_kwargs = {
            "db_alias": ensure_tenant_db_connection(user),
            "config": config,
            "producto_id": producto_id,
            "bodega_id": bodega_id,
            "inicio": inicio,
            "fin": fin,
            "vendedor_id": vendedor_id,
            "origen": origen,
            "payload_cliente": payload_cliente,
            "cliente_data": cliente_data,
            "nota": nota,
            "user": user,
        }
        try:
            try:
                cita, tercero, documento_identidad = cls._crear_cita_en_transaccion(
                    **trans_kwargs
                )
            except (InterfaceError, OperationalError) as exc:
                if not cls._es_error_conexion_cerrada(exc):
                    raise
                stale_alias = trans_kwargs["db_alias"]
                try:
                    connections[stale_alias].close()
                except Exception:  # pylint: disable=broad-exception-caught
                    pass
                try:
                    connections["default"].close()
                except Exception:  # pylint: disable=broad-exception-caught
                    pass
                close_old_connections()
                ensure_tenant_and_catalog_connections(user)
                trans_kwargs["db_alias"] = ensure_tenant_db_connection(user)
                cita, tercero, documento_identidad = cls._crear_cita_en_transaccion(
                    **trans_kwargs
                )
        except AgendaConflictoConcurrenciaError:
            if user and user.is_authenticated and empresa:
                enviar_slot_conflicto_usuario(
                    user.id,
                    {"bodega_id": bodega_id, "inicio": inicio.isoformat()},
                )
            raise

        if empresa:
            enviar_agenda_event_empresa(
                empresa.id,
                {
                    "evento": "cita_creada",
                    "cita_id": cita.id,
                    "bodega_id": bodega_id,
                    "inicio": inicio.isoformat(),
                    "fin": fin.isoformat(),
                    "vendedor_id": vendedor_id,
                    "estado": cita.estado,
                },
            )

        activar_agenda_recordatorios_cron_desde_uso()
        AgendaCorreoNotificacionService.enviar_confirmacion_si_aplica(cita)
        resumen = AgendaTerceroService.resumen_cliente(tercero, documento_identidad)
        return {"cita": cita, "cliente_encontrado": resumen}

    @classmethod
    def marcar_en_atencion(cls, cita_id: int) -> Cita:
        with transaction.atomic(using=resolve_tenant_db_alias()):
            cita = cls._cita_locked(cita_id)
            cls._assert_no_terminal(cita)
            cita.estado = CitaEstadoChoices.EN_ATENCION
            cita.save(update_fields=["estado", "actualizado_en"])
            if not cita.tercero_id:
                cita.tercero = AgendaTerceroService.obtener_o_crear_ligero(
                    documento=cita.documento_identidad,
                    celular=cita.celular,
                )
                cita.save(update_fields=["tercero", "actualizado_en"])
        return cita

    @classmethod
    def _validar_antelacion(
        cls, config: AgendaConfig, inicio: datetime, horas: int
    ) -> None:
        limite = now_bogota() + timedelta(hours=horas)
        if inicio < limite:
            raise AgendaAntelacionError()

    @classmethod
    def cancelar(cls, cita_id: int) -> Cita:
        config = cls._config()
        with transaction.atomic(using=resolve_tenant_db_alias()):
            cita = cls._cita_locked(cita_id)
            cls._assert_no_terminal(cita)
            cls._validar_antelacion(
                config, cita.inicio, config.antelacion_cancelar_horas
            )
            cita.estado = CitaEstadoChoices.CANCELADA
            cita.save(update_fields=["estado", "actualizado_en"])
        cls._evento_empresa(cita, "cita_cancelada")
        return cita

    @classmethod
    def _evento_empresa(cls, cita: Cita, evento: str) -> None:
        empresa = get_current_empresa()
        if not empresa:
            return
        enviar_agenda_event_empresa(
            empresa.id,
            {
                "evento": evento,
                "cita_id": cita.id,
                "bodega_id": cita.bodega_id,
                "inicio": cita.inicio.isoformat(),
                "fin": cita.fin.isoformat(),
                "vendedor_id": cita.vendedor_id,
                "estado": cita.estado,
            },
        )

    @classmethod
    def detalle(cls, cita_id: int) -> Dict[str, Any]:
        cita = cls._cita_o_error(cita_id, select_related=("producto", "bodega"))
        tercero = cita.tercero or AgendaTerceroService.buscar_por_documento(
            cita.documento_identidad
        )
        return {
            "cita": cita,
            "cliente_encontrado": AgendaTerceroService.resumen_cliente(
                tercero, cita.documento_identidad
            ),
        }

    @classmethod
    def actualizar_nota(cls, cita_id: int, nota: str) -> Cita:
        cita = cls._cita_o_error(cita_id)
        cls._assert_no_terminal(cita)
        cita.nota = (nota or "").strip()
        cita.save(update_fields=["nota", "actualizado_en"])
        return cita

    @classmethod
    def reprogramar(  # pylint: disable=too-many-arguments
        cls,
        cita_id: int,
        *,
        inicio: datetime,
        vendedor_id: Optional[int] = None,
        user: Optional[AbstractUser] = None,
    ) -> Cita:
        config = cls._config()
        cita = cls._cita_o_error(cita_id)
        cls._assert_no_terminal(cita)
        if cita.estado != CitaEstadoChoices.RESERVADA:
            raise AgendaCitaTerminalError()
        cls._validar_antelacion(
            config, cita.inicio, config.antelacion_reprogramar_horas
        )
        cls._validar_antelacion_reserva(config, inicio)
        vid = vendedor_id if vendedor_id is not None else cita.vendedor_id
        if config.pedir_profesional and not vid:
            from ewoa.agenda.errors.errores_agenda import (
                AgendaProfesionalRequeridoError,
            )

            raise AgendaProfesionalRequeridoError()
        fin = cls._calcular_fin(cita.producto_id, inicio)
        empresa = get_current_empresa()
        db_alias = resolve_tenant_db_alias(user)
        try:
            with transaction.atomic(using=db_alias):
                cita_locked = cls._cita_locked(cita.id)
                cls._assert_no_terminal(cita_locked)
                if cita_locked.estado != CitaEstadoChoices.RESERVADA:
                    raise AgendaCitaTerminalError()
                cls._bloquear_y_validar_slot(
                    config=config,
                    bodega_id=cita_locked.bodega_id,
                    producto_id=cita_locked.producto_id,
                    inicio=inicio,
                    fin=fin,
                    vendedor_id=vid,
                    excluir_cita_id=cita_locked.id,
                )
                cita_locked.inicio = inicio
                cita_locked.fin = fin
                cita_locked.vendedor_id = vid
                cita_locked.confirmacion_enviada_at = None
                cita_locked.save(
                    update_fields=[
                        "inicio",
                        "fin",
                        "vendedor_id",
                        "confirmacion_enviada_at",
                        "actualizado_en",
                    ]
                )
                cita = cita_locked
        except AgendaConflictoConcurrenciaError:
            if user and user.is_authenticated and empresa:
                enviar_slot_conflicto_usuario(
                    user.id,
                    {"bodega_id": cita.bodega_id, "inicio": inicio.isoformat()},
                )
            raise
        cls._evento_empresa(cita, "cita_actualizada")
        AgendaCorreoNotificacionService.enviar_confirmacion_si_aplica(cita)
        return cita

    @classmethod
    def marcar_no_asistio(cls, cita_id: int) -> Cita:
        with transaction.atomic(using=resolve_tenant_db_alias()):
            cita = cls._cita_locked(cita_id)
            cls._assert_no_terminal(cita)
            if cita.estado != CitaEstadoChoices.RESERVADA:
                raise AgendaCitaTerminalError()
            if now_bogota() < cita.inicio:
                raise AgendaNoAsistioAntesInicioError()
            cita.estado = CitaEstadoChoices.NO_ASISTIO
            cita.save(update_fields=["estado", "actualizado_en"])
        cls._evento_empresa(cita, "cita_actualizada")
        return cita

    @classmethod
    def marcar_atendida(cls, cita_id: int) -> Cita:
        with transaction.atomic(using=resolve_tenant_db_alias()):
            cita = cls._cita_locked(cita_id)
            cls._assert_no_terminal(cita)
            if cita.estado not in (
                CitaEstadoChoices.RESERVADA,
                CitaEstadoChoices.EN_ATENCION,
            ):
                raise AgendaCitaTerminalError()
            cita.estado = CitaEstadoChoices.ATENDIDA
            cita.save(update_fields=["estado", "actualizado_en"])
        cls._evento_empresa(cita, "cita_actualizada")
        return cita

    @classmethod
    def marcar_pagada(cls, cita_id: int, documento_id: int) -> Cita:
        with transaction.atomic(using=resolve_tenant_db_alias()):
            cita = cls._cita_locked(cita_id)
            cls._assert_no_terminal(cita)
            if cita.estado not in (
                CitaEstadoChoices.RESERVADA,
                CitaEstadoChoices.EN_ATENCION,
            ):
                raise AgendaCitaTerminalError()
            cita.estado = CitaEstadoChoices.PAGADA
            cita.documento_id = int(documento_id)
            cita.save(update_fields=["estado", "documento_id", "actualizado_en"])
        cls._evento_empresa(cita, "cita_actualizada")
        return cita

    @classmethod
    def resumen_dia(
        cls, fecha, bodega_id: Optional[int] = None, sede_id: Optional[int] = None
    ) -> Dict[str, Any]:
        if bodega_id is None and sede_id is not None:
            bodega_id = sede_id
        from datetime import date
        from decimal import Decimal

        if isinstance(fecha, str):
            fecha = date.fromisoformat(fecha)
        qs = Cita.objects.filter(inicio__date=fecha)
        if bodega_id:
            qs = qs.filter(bodega_id=int(bodega_id))
        total_citas = qs.count()
        activas = qs.filter(estado__in=CITA_ESTADOS_ACTIVOS)
        estimado = Decimal("0")
        for cita in activas.select_related("producto"):
            estimado += cita.producto.precio_venta_export or Decimal("0")
        slots_libres = 0
        if bodega_id and activas.exists():
            producto_id = activas.first().producto_id
            for slot in AgendaDisponibilidadService.slots(
                bodega_id=int(bodega_id),
                fecha=fecha,
                producto_id=producto_id,
            ):
                if slot.get("disponible"):
                    slots_libres += 1
        return {
            "fecha": fecha.isoformat(),
            "total_citas": total_citas,
            "slots_libres_aprox": slots_libres,
            "estimado_cobro": str(estimado),
        }

    @classmethod
    def _cita_por_codigo(cls, codigo: str) -> Cita:
        try:
            return Cita.objects.get(codigo=codigo)
        except Cita.DoesNotExist:
            raise AgendaGestionTokenInvalidoError() from None

    @classmethod
    def _validar_gestion(cls, cita: Cita, gestion_token: str) -> None:
        if not gestion_token or cita.gestion_token != gestion_token.strip():
            raise AgendaGestionTokenInvalidoError()

    @classmethod
    def detalle_por_codigo_gestion(
        cls, codigo: str, gestion_token: str
    ) -> Dict[str, Any]:
        cita = cls._cita_por_codigo(codigo)
        cls._validar_gestion(cita, gestion_token)
        return cls.detalle(cita.id)

    @classmethod
    def cancelar_por_gestion(cls, codigo: str, gestion_token: str) -> Cita:
        cita = cls._cita_por_codigo(codigo)
        cls._validar_gestion(cita, gestion_token)
        return cls.cancelar(cita.id)

    @classmethod
    def reprogramar_por_gestion(
        cls,
        codigo: str,
        gestion_token: str,
        *,
        inicio: datetime,
        vendedor_id: Optional[int] = None,
    ) -> Cita:
        cita = cls._cita_por_codigo(codigo)
        cls._validar_gestion(cita, gestion_token)
        return cls.reprogramar(
            cita.id,
            inicio=inicio,
            vendedor_id=vendedor_id,
            user=None,
        )

    @classmethod
    def payload_pos(cls, cita_id: int) -> Dict[str, Any]:
        config = cls._config()
        if not config.facturar_desde_agenda or not config.tipo_documento_id:
            from ewoa.agenda.errors.errores_agenda import AgendaFacturacionInactivaError

            raise AgendaFacturacionInactivaError()
        cita = cls._cita_o_error(
            cita_id,
            select_related=("producto", "bodega", "vendedor", "tercero"),
        )
        config = AgendaConfig.objects.select_related("tipo_documento").get(pk=config.pk)
        bodega_id = cita.bodega_id
        precio = cita.producto.precio_venta_export
        if cita.tercero_id and cita.tercero:
            cliente = (cita.tercero.descripcion or "").strip()
        else:
            cliente = ""
        if not cliente:
            cliente = cita.documento_identidad
        profesional = (cita.vendedor.nombre or "").strip() if cita.vendedor_id else ""
        tipo_doc = ""
        if config.tipo_documento_id and config.tipo_documento:
            tipo_doc = config.tipo_documento.descripcion
        hora = cita.inicio.astimezone(tz_bogota()).strftime("%H:%M")
        return {
            "cita_id": cita.id,
            "codigo": cita.codigo,
            "tipo_documento_id": config.tipo_documento_id,
            "bodega_id": bodega_id,
            "vendedor_id": cita.vendedor_id,
            "tercero_id": cita.tercero_id,
            "tercero": {
                "id": cita.tercero_id,
                "documento_identidad": cita.documento_identidad,
                "celular": cita.celular,
                "nombre_pendiente": not bool(cita.tercero_id),
            },
            "items": [
                {
                    "producto_id": cita.producto_id,
                    "descripcion": cita.producto.descripcion,
                    "cantidad": 1,
                    "precio_unitario": str(precio),
                    "origen": "cita",
                }
            ],
            "metadata": {
                "texto_cabecera": f"Desde la cita {cita.codigo}",
                "hora": hora,
                "cliente": cliente,
                "profesional": profesional,
                "tipo_documento": tipo_doc,
                "codigo": cita.codigo,
            },
        }
