from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import List, Optional

from ewoa.agenda.constants import CITA_ESTADOS_ACTIVOS, SLOT_STEP_MINUTES
from ewoa.agenda.errors.errores_agenda import (
    AgendaFueraHorarioError,
    AgendaProfesionalRequeridoError,
    AgendaProfesionalSedeInvalidoError,
    AgendaServicioNoAgendableError,
    AgendaSlotNoDisponibleError,
)
from ewoa.agenda.models import (
    AgendaBodegaConfig,
    AgendaConfig,
    AgendaHorarioDia,
    AgendaServicioConfig,
    AgendaVendedorBodega,
    Cita,
)
from ewoa.agenda.services.config_service import AgendaConfigService
from ewoa.agenda.services.time_utils import (
    combine_local,
    cruzo_descanso,
    now_bogota,
    rangos_solapan,
)


class AgendaDisponibilidadService:  # pylint: disable=too-many-arguments,too-many-locals
    @staticmethod
    def _paso_minutos(duracion_minutos: int) -> int:
        if duracion_minutos <= 0:
            return SLOT_STEP_MINUTES
        return max(1, int(duracion_minutos))

    @classmethod
    def _servicio(cls, producto_id: int) -> AgendaServicioConfig:
        try:
            cfg = AgendaServicioConfig.objects.select_related("producto").get(
                producto_id=producto_id
            )
        except AgendaServicioConfig.DoesNotExist:
            raise AgendaServicioNoAgendableError() from None
        if not cfg.agendable or cfg.duracion_minutos <= 0:
            raise AgendaServicioNoAgendableError()
        return cfg

    @classmethod
    def _horario_dia(cls, bodega_id: int, fecha: date) -> AgendaHorarioDia:
        dia = fecha.weekday()
        return AgendaHorarioDia.objects.get(bodega_id=bodega_id, dia_semana=dia)

    @classmethod
    def _citas_activas(cls, bodega_id: int, fecha: date) -> List[Cita]:
        inicio_d = combine_local(fecha, time(0, 0))
        fin_d = inicio_d + timedelta(days=1)
        return list(
            Cita.objects.filter(
                bodega_id=bodega_id,
                estado__in=CITA_ESTADOS_ACTIVOS,
                inicio__gte=inicio_d,
                inicio__lt=fin_d,
            )
        )

    @classmethod
    def slot_disponible(  # pylint: disable=too-many-arguments
        cls,
        *,
        config: AgendaConfig,
        bodega_id: int,
        inicio: datetime,
        fin: datetime,
        vendedor_id: Optional[int],
        citas: List[Cita],
        excluir_cita_id: Optional[int] = None,
    ) -> bool:
        solapadas = []
        for cita in citas:
            if excluir_cita_id and cita.id == excluir_cita_id:
                continue
            if not rangos_solapan(inicio, fin, cita.inicio, cita.fin):
                continue
            if config.pedir_profesional:
                if vendedor_id and cita.vendedor_id == vendedor_id:
                    solapadas.append(cita)
            else:
                solapadas.append(cita)
        if config.pedir_profesional:
            return len(solapadas) == 0
        return len(solapadas) < max(1, config.cupos_simultaneos)

    @classmethod
    def validar_inicio_para_reserva(  # pylint: disable=too-many-arguments
        cls,
        *,
        bodega_id: int,
        producto_id: int,
        inicio: datetime,
        fin: datetime,
        vendedor_id: Optional[int],
        excluir_cita_id: Optional[int] = None,
    ) -> AgendaConfig:
        """
        Valida bodega, horario del día, descanso, servicio agendable y profesional; los
        cupos se comprueban después al reservar.
        """
        config = AgendaConfigService.get_or_create()
        servicio = cls._servicio(producto_id)
        ok_bodega = AgendaBodegaConfig.objects.filter(
            bodega_id=bodega_id, activa=True, bodega__activo=True
        ).exists()
        if not ok_bodega:
            raise AgendaFueraHorarioError()
        fecha = inicio.date()
        try:
            horario = cls._horario_dia(bodega_id, fecha)
        except AgendaHorarioDia.DoesNotExist:
            raise AgendaFueraHorarioError() from None
        if horario.cerrado or not horario.hora_apertura or not horario.hora_cierre:
            raise AgendaFueraHorarioError()
        apertura = combine_local(fecha, horario.hora_apertura)
        cierre = combine_local(fecha, horario.hora_cierre)
        if inicio < apertura or fin > cierre:
            raise AgendaFueraHorarioError()
        if cruzo_descanso(
            inicio,
            fin,
            horario.descanso_inicio,
            horario.descanso_fin,
        ):
            raise AgendaFueraHorarioError()
        if vendedor_id and config.pedir_profesional:
            ok = AgendaVendedorBodega.objects.filter(
                bodega_id=bodega_id,
                vendedor_id=vendedor_id,
                activo=True,
            ).exists()
            if not ok:
                raise AgendaProfesionalSedeInvalidoError()
        cls._validar_antelacion_reserva(config, inicio, fecha)
        offset = inicio - apertura
        step_seconds = cls._paso_minutos(servicio.duracion_minutos) * 60
        if offset.total_seconds() < 0 or offset.total_seconds() % step_seconds:
            raise AgendaSlotNoDisponibleError()
        return config

    @classmethod
    def _validar_antelacion_reserva(
        cls, config: AgendaConfig, inicio: datetime, fecha: date
    ) -> None:
        if fecha != now_bogota().date():
            return
        min_inicio = now_bogota() + timedelta(hours=config.antelacion_reserva_horas)
        if inicio < min_inicio:
            from ewoa.agenda.errors.errores_agenda import AgendaAntelacionError

            raise AgendaAntelacionError()

    @classmethod
    def slots(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        *,
        bodega_id: int,
        fecha: date,
        producto_id: int,
        vendedor_id: Optional[int] = None,
        excluir_cita_id: Optional[int] = None,
    ) -> List[dict]:
        config = AgendaConfigService.get_or_create()
        if config.pedir_profesional and not vendedor_id:
            raise AgendaProfesionalRequeridoError()
        servicio = cls._servicio(producto_id)
        duracion = timedelta(minutes=servicio.duracion_minutos)
        try:
            horario = cls._horario_dia(bodega_id, fecha)
        except AgendaHorarioDia.DoesNotExist:
            return []
        if horario.cerrado or not horario.hora_apertura or not horario.hora_cierre:
            return []
        citas = cls._citas_activas(bodega_id, fecha)
        cursor = combine_local(fecha, horario.hora_apertura)
        cierre = combine_local(fecha, horario.hora_cierre)
        step = timedelta(minutes=cls._paso_minutos(servicio.duracion_minutos))
        ahora = now_bogota()
        min_inicio = None
        if fecha == ahora.date():
            min_inicio = ahora + timedelta(hours=config.antelacion_reserva_horas)
        resultado: List[dict] = []
        while cursor + duracion <= cierre:
            if min_inicio is not None and cursor < min_inicio:
                cursor += step
                continue
            fin_slot = cursor + duracion
            if cruzo_descanso(
                cursor,
                fin_slot,
                horario.descanso_inicio,
                horario.descanso_fin,
            ):
                cursor += step
                continue
            ok = cls.slot_disponible(
                config=config,
                bodega_id=bodega_id,
                inicio=cursor,
                fin=fin_slot,
                vendedor_id=vendedor_id,
                citas=citas,
                excluir_cita_id=excluir_cita_id,
            )
            resultado.append(
                {
                    "inicio": cursor.isoformat(),
                    "fin": fin_slot.isoformat(),
                    "disponible": ok,
                }
            )
            cursor += step
        return resultado

    @classmethod
    def fechas_resumen(  # pylint: disable=too-many-arguments
        cls,
        *,
        bodega_id: int,
        producto_id: int,
        desde: date,
        hasta: date,
        vendedor_id: Optional[int] = None,
    ) -> tuple[List[str], List[dict]]:
        if hasta < desde:
            return [], []
        libres: List[str] = []
        dias: List[dict] = []
        cursor = desde
        while cursor <= hasta:
            slots = cls.slots(
                bodega_id=bodega_id,
                fecha=cursor,
                producto_id=producto_id,
                vendedor_id=vendedor_id,
            )
            if not slots:
                cursor += timedelta(days=1)
                continue
            con_libre = any(s.get("disponible") for s in slots)
            iso = cursor.isoformat()
            dias.append({"fecha": iso, "con_disponibilidad": con_libre})
            if con_libre:
                libres.append(iso)
            cursor += timedelta(days=1)
        return libres, dias

    @classmethod
    def fechas_con_slots(  # pylint: disable=too-many-arguments
        cls,
        *,
        bodega_id: int,
        producto_id: int,
        desde: date,
        hasta: date,
        vendedor_id: Optional[int] = None,
    ) -> List[str]:
        libres, _ = cls.fechas_resumen(
            bodega_id=bodega_id,
            producto_id=producto_id,
            desde=desde,
            hasta=hasta,
            vendedor_id=vendedor_id,
        )
        return libres
