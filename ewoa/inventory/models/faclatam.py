"""Modelos para Faclatam"""

from typing import List

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class FaclatamPeticionEstado(models.TextChoices):
    """Estados de una petición a Faclatam"""

    PENDIENTE = "PENDIENTE", _("Pendiente")
    PROCESANDO = "PROCESANDO", _("Procesando")
    COMPLETADO = "COMPLETADO", _("Completado")
    ERROR = "ERROR", _("Error")
    TIMEOUT = "TIMEOUT", _("Timeout")


class FaclatamPeticion(CreateUpdateMixin):
    """Modelo para tracking de peticiones a Faclatam/DIAN"""

    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.CASCADE,
        related_name="faclatam_peticiones",
        verbose_name=_("Documento"),
        null=True,
        blank=True,
        help_text=_(
            "Obligatorio para peticiones de documento; null para certificados u otros"
        ),
    )
    company_id = models.IntegerField(
        _("ID de la empresa"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_("ID de SuscriptorEmpresa en la base de datos de Admin"),
    )
    estado = models.CharField(
        max_length=20,
        choices=FaclatamPeticionEstado.choices,
        default=FaclatamPeticionEstado.PENDIENTE,
        verbose_name=_("Estado"),
    )
    payload = models.JSONField(
        default=dict,
        verbose_name=_("Payload enviado"),
        help_text=_("Datos enviados a Faclatam/DIAN"),
    )
    respuesta = models.JSONField(
        default=dict,
        null=True,
        blank=True,
        verbose_name=_("Respuesta recibida"),
        help_text=_("Respuesta de Faclatam/DIAN"),
    )
    intentos = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name=_("Intentos"),
    )
    max_intentos = models.IntegerField(
        default=10,
        validators=[MinValueValidator(1)],
        verbose_name=_("Máximo de intentos"),
    )
    error_mensaje = models.TextField(
        null=True,
        blank=True,
        verbose_name=_("Mensaje de error"),
    )
    procesado_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Fecha de procesamiento"),
    )
    sqs_message_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
        verbose_name=_("SQS Message ID"),
        help_text=_(
            "ID del mensaje en SQS (usado para identificar la petición en callbacks)"
        ),
    )
    endpoint = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name=_("Endpoint API"),
        help_text=_(
            "Ruta usada en la API Faclatam, ej. /api/ubl2.1/invoice o /api/ubl2.1/numbering-range"
        ),
    )
    eventos_siguientes = models.JSONField(
        null=True,
        blank=True,
        default=list,
        verbose_name=_("Eventos siguientes"),
        help_text=_(
            "Lista de eventos DIAN a encolar tras el callback de este (cada uno {tipo, tipo_rechazo?}). "
            "Se usa para enviar eventos uno por uno a SQS tras confirmar cada callback."
        ),
    )

    class Meta:
        verbose_name = _("Petición Faclatam")
        verbose_name_plural = _("Peticiones Faclatam")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["estado", "-created_at"]),
            models.Index(fields=["documento", "-created_at"]),
            models.Index(fields=["sqs_message_id"]),
            models.Index(fields=["company_id", "-created_at"]),
        ]

    def __str__(self):
        doc = (
            f"Doc: {self.documento_id}"
            if self.documento_id
            else self.endpoint or "sin doc"
        )
        return f"Petición {self.id} - {self.estado} - {doc}"

    def puede_reintentar(self) -> bool:
        """Verifica si la petición puede ser reintentada"""
        return (
            self.estado
            in [FaclatamPeticionEstado.ERROR, FaclatamPeticionEstado.TIMEOUT]
            and self.intentos < self.max_intentos
        )

    def marcar_como_procesando(self):
        """Marca la petición como procesando"""
        self.estado = FaclatamPeticionEstado.PROCESANDO
        self.save(update_fields=["estado", "updated_at"])

    def marcar_como_completado(self, respuesta: dict):
        """Marca la petición como completada"""
        from django.utils import timezone

        self.estado = FaclatamPeticionEstado.COMPLETADO
        self.respuesta = respuesta
        self.procesado_at = timezone.now()
        self.save(update_fields=["estado", "respuesta", "procesado_at", "updated_at"])

    def marcar_como_error(self, error_mensaje: str):
        """Marca la petición como error"""
        self.estado = FaclatamPeticionEstado.ERROR
        self.error_mensaje = error_mensaje
        self.intentos += 1
        self.save(update_fields=["estado", "error_mensaje", "intentos", "updated_at"])

    def marcar_como_timeout(self):
        """Marca la petición como timeout"""
        self.estado = FaclatamPeticionEstado.TIMEOUT
        self.intentos += 1
        self.save(update_fields=["estado", "intentos", "updated_at"])

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        """Define las columnas para exportar"""
        return [
            ExportarColumnaProp(llave="id", titulo="ID", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="documento_id", titulo="Documento ID", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="endpoint", titulo="Endpoint API", ancho_porcentaje=25
            ),
            ExportarColumnaProp(llave="estado", titulo="Estado", ancho_porcentaje=15),
            ExportarColumnaProp(
                llave="intentos", titulo="Intentos", ancho_porcentaje=10
            ),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha Creación", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="procesado_at", titulo="Fecha Procesamiento", ancho_porcentaje=20
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        """Define los campos para importar"""
        return [
            CampoDescripcionTipoImportar(
                llave="documento_id", titulo="Documento ID", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="estado",
                titulo="Estado",
                tipo=str,
            ),
        ]


class FaclatamCallbackLog(CreateUpdateMixin):
    """
    Registro de cada respuesta de callback recibida desde Faclatam (intento de envío).
    Sirve como auditoría y trazabilidad de todas las respuestas recibidas por el endpoint de callback.
    """

    peticion = models.ForeignKey(
        FaclatamPeticion,
        on_delete=models.CASCADE,
        related_name="callback_logs",
        verbose_name=_("Petición"),
        null=True,
        blank=True,
        help_text=_(
            "Petición asociada (puede ser null si se registra antes de resolverla)"
        ),
    )
    company_id = models.IntegerField(
        _("ID de la empresa"),
        db_index=True,
        help_text=_("ID de SuscriptorEmpresa en la base de datos de Admin"),
    )
    sqs_message_id = models.CharField(
        max_length=100,
        verbose_name=_("SQS Message ID"),
        db_index=True,
    )
    document_id = models.IntegerField(
        _("ID del documento"),
        null=True,
        blank=True,
        db_index=True,
    )
    endpoint = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name=_("Endpoint API"),
    )
    estado = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        verbose_name=_("Estado recibido en callback"),
    )
    payload = models.JSONField(
        default=dict,
        verbose_name=_("Payload del callback"),
        help_text=_("Copia del body recibido en el callback (request.data)"),
    )

    class Meta:
        verbose_name = _("Log de callback Faclatam")
        verbose_name_plural = _("Logs de callbacks Faclatam")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company_id", "-created_at"]),
            models.Index(fields=["sqs_message_id"]),
            models.Index(fields=["document_id", "-created_at"]),
        ]

    def __str__(self):
        return (
            f"Callback {self.id} - company={self.company_id} - "
            f"sqs={self.sqs_message_id} - estado={self.estado}"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        """Define las columnas para exportar (log de solo lectura, uso administrativo)."""
        return [
            ExportarColumnaProp(llave="id", titulo="ID", ancho_porcentaje=5),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha", ancho_porcentaje=18
            ),
            ExportarColumnaProp(llave="estado", titulo="Estado", ancho_porcentaje=12),
            ExportarColumnaProp(
                llave="endpoint", titulo="Endpoint", ancho_porcentaje=25
            ),
            ExportarColumnaProp(
                llave="sqs_message_id", titulo="SQS Message ID", ancho_porcentaje=25
            ),
            ExportarColumnaProp(
                llave="document_id", titulo="Documento ID", ancho_porcentaje=15
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        """Log de solo escritura por callback; no se importa desde Excel."""
        return []
