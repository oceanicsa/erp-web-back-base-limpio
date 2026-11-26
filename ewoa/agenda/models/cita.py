import secrets

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.agenda.constants import CitaEstadoChoices, CitaOrigenChoices
from ewoa.audit.registry import auditlog

# pylint: disable=duplicate-code


class AgendaSecuencia(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    ultimo_numero = models.PositiveIntegerField(default=0)


@auditlog.register()
class Cita(models.Model):
    codigo = models.CharField(max_length=32, unique=True, db_index=True)
    bodega = models.ForeignKey(
        to="inventory.Bodega",
        on_delete=models.PROTECT,
        related_name="agenda_citas",
        null=True,
        blank=True,
    )
    vendedor = models.ForeignKey(
        to="common.Vendedores",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    producto = models.ForeignKey(
        to="inventory.Producto",
        on_delete=models.PROTECT,
        related_name="+",
    )
    tercero = models.ForeignKey(
        to="common.Tercero",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    documento_identidad = models.CharField(max_length=50)
    celular = models.CharField(max_length=50)
    nota = models.TextField(blank=True, default="")
    inicio = models.DateTimeField(db_index=True)
    fin = models.DateTimeField(db_index=True)
    estado = models.CharField(
        max_length=20,
        choices=CitaEstadoChoices.choices,
        default=CitaEstadoChoices.RESERVADA,
        db_index=True,
    )
    documento = models.ForeignKey(
        to="inventory.Documento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    origen = models.CharField(
        max_length=10,
        choices=CitaOrigenChoices.choices,
        default=CitaOrigenChoices.AGENDA,
    )
    gestion_token = models.CharField(max_length=64, unique=True)
    confirmacion_enviada_at = models.DateTimeField(null=True, blank=True)
    recordatorio_enviado_at = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("cita")
        verbose_name_plural = _("citas")
        indexes = [
            models.Index(fields=["bodega", "inicio"]),
            models.Index(fields=["vendedor", "inicio"]),
        ]

    @staticmethod
    def nuevo_gestion_token() -> str:
        return secrets.token_urlsafe(32)
