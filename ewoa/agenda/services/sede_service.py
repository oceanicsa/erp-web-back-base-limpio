from __future__ import annotations

from datetime import time
from typing import Any, Dict, List, Optional

from django.db import transaction

from ewoa.agenda.errors.errores_agenda import (
    AgendaBodegaConCitasError,
    AgendaBodegaDuplicadaError,
    AgendaHorarioDiaInvalidoError,
)
from ewoa.agenda.models import (
    AgendaBodegaConfig,
    AgendaHorarioDia,
    AgendaVendedorBodega,
    Cita,
)
from ewoa.agenda.services.catalog_sync import (
    activar_agenda_recordatorios_cron_desde_uso,
)
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.models.bodega import Bodega


class AgendaBodegaService:
    @staticmethod
    def _bodega_dict(config: AgendaBodegaConfig) -> Dict[str, Any]:
        bodega = config.bodega
        return {
            "id": bodega.pk,
            "bodega_id": bodega.pk,
            "nombre": bodega.descripcion,
            "direccion": (bodega.direccion or "").strip(),
            "prefijo": bodega.prefijo,
            "activa": config.activa,
        }

    @classmethod
    def listar(cls, *, solo_activas: bool = False) -> List[Dict[str, Any]]:
        qs = (
            AgendaBodegaConfig.objects.select_related("bodega")
            .filter(bodega__activo=True)
            .order_by("bodega__descripcion")
        )
        if solo_activas:
            qs = qs.filter(activa=True)
        return [cls._bodega_dict(c) for c in qs]

    @classmethod
    def _horario_default(cls, bodega_id: int) -> None:
        for dia in range(7):
            AgendaHorarioDia.objects.get_or_create(
                bodega_id=bodega_id,
                dia_semana=dia,
                defaults={
                    "cerrado": False,
                    "hora_apertura": time(8, 0),
                    "hora_cierre": time(18, 0),
                    "descanso_inicio": time(12, 0),
                    "descanso_fin": time(13, 0),
                },
            )

    @classmethod
    @transaction.atomic
    def crear(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        bodega_id = int(data["bodega_id"])
        if not Bodega.objects.filter(pk=bodega_id, activo=True).exists():
            raise BodegaNotFoundError()
        if AgendaBodegaConfig.objects.filter(bodega_id=bodega_id).exists():
            raise AgendaBodegaDuplicadaError()
        config = AgendaBodegaConfig.objects.create(
            bodega_id=bodega_id,
            activa=bool(data.get("activa", True)),
        )
        cls._horario_default(bodega_id)
        activar_agenda_recordatorios_cron_desde_uso()
        return cls._bodega_dict(config)

    @classmethod
    @transaction.atomic
    def actualizar(cls, bodega_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            config = AgendaBodegaConfig.objects.select_related("bodega").get(
                bodega_id=bodega_id
            )
        except AgendaBodegaConfig.DoesNotExist:
            raise BodegaNotFoundError() from None
        if "activa" in data:
            config.activa = bool(data["activa"])
            config.save(update_fields=["activa"])
        if "direccion" in data:
            bodega = config.bodega
            bodega.direccion = str(data["direccion"] or "")[:250]
            bodega.save(update_fields=["direccion"])
        return cls._bodega_dict(config)

    @classmethod
    @transaction.atomic
    def eliminar(cls, bodega_id: int) -> None:
        if Cita.objects.filter(bodega_id=bodega_id).exists():
            raise AgendaBodegaConCitasError()
        AgendaHorarioDia.objects.filter(bodega_id=bodega_id).delete()
        AgendaVendedorBodega.objects.filter(bodega_id=bodega_id).delete()
        AgendaBodegaConfig.objects.filter(bodega_id=bodega_id).delete()

    @classmethod
    def horario_get(cls, bodega_id: int) -> List[Dict[str, Any]]:
        dias = AgendaHorarioDia.objects.filter(bodega_id=bodega_id).order_by(
            "dia_semana"
        )
        return [
            {
                "dia_semana": h.dia_semana,
                "cerrado": h.cerrado,
                "hora_apertura": h.hora_apertura,
                "hora_cierre": h.hora_cierre,
                "descanso_inicio": h.descanso_inicio,
                "descanso_fin": h.descanso_fin,
            }
            for h in dias
        ]

    @classmethod
    @transaction.atomic
    def horario_put(
        cls, bodega_id: int, dias: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        if not AgendaBodegaConfig.objects.filter(bodega_id=bodega_id).exists():
            raise BodegaNotFoundError()
        AgendaHorarioDia.objects.filter(bodega_id=bodega_id).delete()
        for item in dias:
            cerrado = bool(item.get("cerrado", False))
            if not cerrado and (
                not item.get("hora_apertura") or not item.get("hora_cierre")
            ):
                raise AgendaHorarioDiaInvalidoError(dia_semana=int(item["dia_semana"]))
            AgendaHorarioDia.objects.create(
                bodega_id=bodega_id,
                dia_semana=int(item["dia_semana"]),
                cerrado=cerrado,
                hora_apertura=item.get("hora_apertura"),
                hora_cierre=item.get("hora_cierre"),
                descanso_inicio=item.get("descanso_inicio"),
                descanso_fin=item.get("descanso_fin"),
            )
        return cls.horario_get(bodega_id)

    @classmethod
    @transaction.atomic
    def sync_vendedores_config(
        cls, vendedores_por_bodega: Optional[List[Dict[str, Any]]]
    ) -> None:
        if not vendedores_por_bodega:
            return
        for bloque in vendedores_por_bodega:
            bodega_id = int(bloque.get("bodega_id") or bloque.get("sede_id") or 0)
            if not bodega_id:
                continue
            ids = {int(v) for v in bloque.get("vendedor_ids", [])}
            AgendaVendedorBodega.objects.filter(bodega_id=bodega_id).exclude(
                vendedor_id__in=ids
            ).delete()
            for vid in ids:
                AgendaVendedorBodega.objects.update_or_create(
                    bodega_id=bodega_id,
                    vendedor_id=vid,
                    defaults={"activo": True},
                )

    @classmethod
    def vendedores_por_sede(cls, bodega_id: int) -> List[Dict[str, Any]]:
        """Compat: ``sede_id`` en API = id de bodega."""
        return cls.vendedores_por_bodega(bodega_id)

    @classmethod
    def vendedores_por_bodega(cls, bodega_id: int) -> List[Dict[str, Any]]:
        filas = (
            AgendaVendedorBodega.objects.filter(bodega_id=bodega_id, activo=True)
            .values("vendedor_id", "vendedor__nombre")
            .order_by("vendedor_id")
        )
        return [
            {
                "id": int(fila["vendedor_id"]),
                "nombre": str(fila["vendedor__nombre"] or "").strip(),
            }
            for fila in filas
        ]


# Alias histórico en vistas/urls hasta renombrar rutas.
AgendaSedeService = AgendaBodegaService
