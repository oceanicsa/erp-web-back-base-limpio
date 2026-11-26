"""Migración de clientes actuales a proceso diario (documento técnico §10)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.models.documentos import Documento
from ewoa.pos.constants import (
    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
    CONFIG_UNIFICACION_POS_FACTURACION_UI,
    CONFIG_USA_PROCESO_DIARIO,
    TIPO_OPERACION_RESTAURANTE,
    TIPO_OPERACION_RETAIL,
)
from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.kds import PosKdsItemInfo, PosKdsSeccion

DIAS_VENTANA_USO_POS = 90


@dataclass(frozen=True)
class ResultadoMigracionProcesoDiario:
    usa_proceso_diario: bool
    tipo_operacion: str | None
    dia_abierto: bool
    uso_pos_reciente: bool
    aplicado: bool
    motivo: str


class MigracionProcesoDiarioService:
    """Calcula y aplica ``usa_proceso_diario`` / ``tipo_operacion`` en un tenant."""

    def __init__(self, using: str = "default") -> None:
        self.using = using

    def _hay_dia_abierto(self) -> bool:
        return (
            PosControlDiario.objects.using(self.using)
            .filter(esta_aperturado=True)
            .exists()
        )

    def _uso_pos_reciente(self, dias: int) -> bool:
        desde = timezone.localdate() - timedelta(days=dias)
        if (
            PosControlDiario.objects.using(self.using)
            .filter(fecha__gte=desde)
            .exists()
        ):
            return True
        return (
            Documento.objects.using(self.using)
            .filter(fecha__gte=desde, mesa_id__isnull=False)
            .exists()
        )

    def _unificacion_ui_apagada_explicita(self) -> bool:
        row = (
            ConfiguracionGeneral.objects.using(self.using)
            .filter(configuracion=CONFIG_UNIFICACION_POS_FACTURACION_UI)
            .first()
        )
        return row is not None and row.valor_booleano is False

    def _es_restaurante(self, dias: int) -> bool:
        """Restaurante si hubo uso de mesa o KDS en la ventana (no mesas huérfanas)."""
        desde = timezone.localdate() - timedelta(days=dias)
        if (
            Documento.objects.using(self.using)
            .filter(fecha__gte=desde, mesa_id__isnull=False)
            .exists()
        ):
            return True
        if (
            PosKdsItemInfo.objects.using(self.using)
            .filter(created_at__date__gte=desde)
            .exists()
        ):
            return True
        if (
            PosSeccionMesa.objects.using(self.using).exists()
            and PosKdsSeccion.objects.using(self.using).exists()
        ):
            return True
        return False

    def _config_existe(self, clave: str) -> bool:
        return (
            ConfiguracionGeneral.objects.using(self.using)
            .filter(configuracion=clave)
            .exists()
        )

    def _guardar(self, tipo: str) -> None:
        manager = ConfiguracionGeneral.objects.using(self.using)
        with transaction.atomic(using=self.using):
            manager.update_or_create(
                configuracion=CONFIG_USA_PROCESO_DIARIO,
                defaults={
                    "valor_booleano": True,
                    "valor_numero": None,
                    "valor_texto": None,
                },
            )
            manager.update_or_create(
                configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                defaults={
                    "valor_texto": tipo,
                    "valor_numero": None,
                    "valor_booleano": None,
                },
            )

    def ejecutar(
        self, *, dry_run: bool = False, dias: int = DIAS_VENTANA_USO_POS
    ) -> ResultadoMigracionProcesoDiario:
        usa_hoy = ConfiguracionGeneral.get_bool(
            CONFIG_USA_PROCESO_DIARIO, False, using_db=self.using
        )
        dia_abierto = self._hay_dia_abierto()
        uso_reciente = self._uso_pos_reciente(dias)

        if usa_hoy and self._config_existe(CONFIG_PROCESO_DIARIO_TIPO_OPERACION):
            return ResultadoMigracionProcesoDiario(
                usa_proceso_diario=True,
                tipo_operacion=None,
                dia_abierto=dia_abierto,
                uso_pos_reciente=uso_reciente,
                aplicado=False,
                motivo="Proceso diario ya configurado; sin cambios.",
            )

        if self._unificacion_ui_apagada_explicita():
            return ResultadoMigracionProcesoDiario(
                usa_proceso_diario=usa_hoy,
                tipo_operacion=None,
                dia_abierto=dia_abierto,
                uso_pos_reciente=uso_reciente,
                aplicado=False,
                motivo=(
                    "Unificación apagada (menú POS legacy); "
                    "migración no modifica flags."
                ),
            )

        if not usa_hoy and not (dia_abierto or uso_reciente):
            return ResultadoMigracionProcesoDiario(
                usa_proceso_diario=False,
                tipo_operacion=None,
                dia_abierto=False,
                uso_pos_reciente=False,
                aplicado=False,
                motivo="Sin uso POS; solo Facturación (sin cambios).",
            )

        tipo = (
            TIPO_OPERACION_RESTAURANTE
            if self._es_restaurante(dias)
            else TIPO_OPERACION_RETAIL
        )
        if not dry_run:
            self._guardar(tipo)
        return ResultadoMigracionProcesoDiario(
            usa_proceso_diario=True,
            tipo_operacion=tipo,
            dia_abierto=dia_abierto,
            uso_pos_reciente=uso_reciente,
            aplicado=not dry_run,
            motivo="Cliente POS: se activa proceso diario.",
        )
