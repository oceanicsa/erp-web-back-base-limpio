"""
Modelos para eventos de documentos electrónicos DIAN (Factura de Compra).
"""

import uuid
from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    DescripcionCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class TipoEventoDianChoices(models.IntegerChoices):
    """Tipos de evento DIAN para factura electrónica."""

    ACUSE_RECIBIDO = 1, _("Acuse Recibido")
    RECLAMO = 2, _("Reclamo")
    RECIBO_BIEN = 3, _("Recibo Bien")
    ACEPTACION_EXPRESA = 4, _("Aceptación Expresa")
    ACEPTACION_TACITA = 5, _("Aceptación Tácita")


@auditlog.register()
class DianTipoRechazoEvento(DescripcionCreateUpdateMixin):
    """Catálogo de tipos de rechazo para evento RECLAMO."""

    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    codigo = models.CharField(
        _("código"),
        max_length=10,
        null=True,
        blank=True,
        db_index=True,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("Tipo rechazo evento DIAN")
        verbose_name_plural = _("Tipos rechazo evento DIAN")
        db_table = "ttp_dian_tipo_rechazo_evento"
        ordering = ["descripcion"]

    def __str__(self):
        return f"{self.codigo or ''} - {self.descripcion}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        """Columnas exportables para catálogo de tipo rechazo DIAN."""
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=30),
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=70
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        """Campos importables para catálogo de tipo rechazo DIAN."""
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
        ]


@auditlog.register()
class DocumentoElectronicoEvento(CreateUpdateMixin):
    """Registro de eventos DIAN enviados exitosamente para un documento electrónico."""

    documento_electronico = models.ForeignKey(
        "inventory.DocumentoElectronico",
        on_delete=models.CASCADE,
        related_name="eventos",
        null=False,
        blank=False,
    )
    inc_folio = models.ForeignKey(
        "core.IncFolio",
        on_delete=models.RESTRICT,
        related_name="eventos_documento_electronico",
        null=True,
        blank=True,
    )
    tipo_evento = models.SmallIntegerField(
        choices=TipoEventoDianChoices.choices,
        null=False,
        blank=False,
        db_index=True,
    )
    tipo_rechazo = models.ForeignKey(
        DianTipoRechazoEvento,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos_documento",
    )
    fecha_envio = models.DateTimeField(null=False, blank=False)
    respuesta = models.JSONField(default=dict, null=True, blank=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("Evento documento electrónico")
        verbose_name_plural = _("Eventos documento electrónico")
        db_table = "inm_documento_electr_evento"
        ordering = ["-fecha_envio"]
        indexes = [
            models.Index(fields=["documento_electronico", "tipo_evento"]),
        ]
        unique_together = [["documento_electronico", "tipo_evento"]]

    def __str__(self):
        return f"DocElec {self.documento_electronico_id} - {self.get_tipo_evento_display()}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        """Columnas para exportar eventos de documentos electrónicos."""
        return [
            ExportarColumnaProp(
                llave="documento_electronico_id",
                titulo="Documento Electrónico ID",
                ancho_porcentaje=15,
            ),
            ExportarColumnaProp(
                llave="tipo_evento", titulo="Tipo Evento", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="fecha_envio", titulo="Fecha Envío", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="tipo_rechazo", titulo="Tipo Rechazo", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="respuesta", titulo="Respuesta", ancho_porcentaje=40
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        """Campos para importar eventos de documentos electrónicos."""
        return [
            CampoDescripcionTipoImportar(
                llave="documento_electronico_id",
                titulo="Documento Electrónico ID",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="tipo_evento", titulo="Tipo Evento", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_envio", titulo="Fecha Envío", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="tipo_rechazo_id", titulo="Tipo Rechazo ID", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="respuesta", titulo="Respuesta", tipo=dict
            ),
        ]


@auditlog.register()
class DocumentoElectronicoLogEvento(CreateUpdateMixin):
    """Log de intentos de envío de eventos (éxito o fallo)."""

    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.CASCADE,
        related_name="eventos_logs",
        null=False,
        blank=False,
    )
    documento_electronico = models.ForeignKey(
        "inventory.DocumentoElectronico",
        on_delete=models.CASCADE,
        related_name="eventos_logs",
        null=False,
        blank=False,
    )
    tipo_evento = models.SmallIntegerField(
        choices=TipoEventoDianChoices.choices,
        null=False,
        blank=False,
    )
    tipo_rechazo = models.ForeignKey(
        DianTipoRechazoEvento,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos_logs",
    )
    fecha_hora = models.DateTimeField(null=False, blank=False)
    exito = models.BooleanField(null=False, blank=False, default=False)
    mensaje_respuesta = models.TextField(null=True, blank=True)
    payload_enviado = models.JSONField(default=dict, null=True, blank=True)
    response_recibido = models.JSONField(default=dict, null=True, blank=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("Log evento documento electrónico")
        verbose_name_plural = _("Logs eventos documento electrónico")
        db_table = "inm_documento_electr_log_evento"
        ordering = ["-fecha_hora"]
        indexes = [
            models.Index(fields=["documento_electronico"]),
            models.Index(fields=["documento"]),
        ]

    def __str__(self):
        return f"Log Doc {self.documento_id} - {self.get_tipo_evento_display()} - {'OK' if self.exito else 'Error'}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        """Columnas para exportar logs de eventos."""
        return [
            ExportarColumnaProp(
                llave="documento_id", titulo="Documento ID", ancho_porcentaje=10
            ),
            ExportarColumnaProp(
                llave="tipo_evento", titulo="Tipo Evento", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="fecha_hora", titulo="Fecha/Hora", ancho_porcentaje=15
            ),
            ExportarColumnaProp(llave="exito", titulo="Éxito", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="mensaje_respuesta", titulo="Mensaje", ancho_porcentaje=50
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        """Campos para importar logs de eventos."""
        return [
            CampoDescripcionTipoImportar(
                llave="documento_id", titulo="Documento ID", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="tipo_evento", titulo="Tipo Evento", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_hora", titulo="Fecha/Hora", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="exito", titulo="Éxito", tipo=bool),
            CampoDescripcionTipoImportar(
                llave="mensaje_respuesta", titulo="Mensaje", tipo=str
            ),
        ]
