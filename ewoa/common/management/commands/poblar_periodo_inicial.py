"""
Django management command para crear el período del mes actual abierto.

Uso:
    python manage.py poblar_periodo_inicial
"""

from django.core.management.base import BaseCommand

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.services.periodo_services import PeriodoService


class Command(BaseCommand):
    """Crea el período del mes calendario actual en estado abierto."""

    help = "Crea el período del mes actual abierto (provisioning de nueva empresa)."

    def handle(self, *args, **options):
        periodo = PeriodoService.sembrar_periodo_inicial_empresa()
        estado = (
            "abierto" if periodo.estado == EstadoPeriodoChoices.ABIERTO else "cerrado"
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Período {periodo.anio}-{periodo.mes:02d} ({periodo.descripcion}) "
                f"listo — estado: {estado}."
            )
        )
