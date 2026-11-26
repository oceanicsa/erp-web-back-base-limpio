"""Trabajos en segundo plano: importación movimientos de facturación."""

import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _


class EstadoImportarMovimientosJob(models.TextChoices):
    PENDIENTE = "pendiente", _("Pendiente")
    PROCESANDO = "procesando", _("Procesando")
    COMPLETADO = "completado", _("Completado")
    ERROR = "error", _("Error")


class ImportarMovimientosFacturacionJob(models.Model):
    """Estado de una importación Excel ejecutada fuera de la petición HTTP."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    usuario_id = models.PositiveIntegerField(_("usuario"))
    tipo_documento_id = models.PositiveIntegerField(_("tipo de documento"))
    archivo = models.FileField(
        upload_to="import_movimientos_facturacion/%Y/%m/",
        max_length=500,
    )
    nombre_archivo_original = models.CharField(max_length=255, blank=True)
    estado = models.CharField(
        max_length=20,
        choices=EstadoImportarMovimientosJob.choices,
        default=EstadoImportarMovimientosJob.PENDIENTE,
    )
    resultado = models.JSONField(null=True, blank=True)
    mensaje_error = models.TextField(blank=True, default="")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "inp_importar_movimientos_facturacion_job"
        ordering = ("-creado_en",)
        indexes = [
            models.Index(fields=["usuario_id", "estado"]),
        ]

    def __str__(self) -> str:
        return f"ImportJob({self.id}, {self.estado})"
