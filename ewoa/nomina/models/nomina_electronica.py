import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


class EstadoEnvioNelChoices(models.IntegerChoices):
    SIN_ENVIAR = 0, _("Sin enviar")
    ENVIADO_OK = 1, _("Enviado OK")
    PENDIENTE_AUTORIZACION = 2, _("Pendiente autorización DIAN")
    ENVIADO_ERROR = 9, _("Enviado error")


class TipoDocumentoNelChoices(models.IntegerChoices):
    SOPORTE = 0, _("Documento soporte")
    NOTA_REEMPLAZO = 1, _("Nota de ajuste reemplazo")
    NOTA_ELIMINACION = 2, _("Nota de eliminación")


@auditlog.register()
class NominaElectronica(TimestampedModel):
    """
    Documento de nómina electrónica DIAN (un empleado por registro).
    """

    detalle = models.ForeignKey(
        "nomina.NominaDetalle",
        on_delete=models.PROTECT,
        related_name="documentos_electronicos",
        verbose_name=_("detalle de nómina"),
    )
    referencia = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="notas_ajuste",
        verbose_name=_("documento referenciado"),
    )
    proceso_uuid = models.UUIDField(
        _("proceso UUID"),
        db_index=True,
        default=uuid.uuid4,
    )
    tipo_documento = models.PositiveSmallIntegerField(
        _("tipo documento"),
        choices=TipoDocumentoNelChoices.choices,
        default=TipoDocumentoNelChoices.SOPORTE,
    )
    prefijo = models.CharField(_("prefijo"), max_length=5)
    numero = models.PositiveIntegerField(_("número"))
    consecutivo = models.CharField(_("consecutivo"), max_length=50, blank=True)
    estado_envio = models.PositiveSmallIntegerField(
        _("estado envío"),
        choices=EstadoEnvioNelChoices.choices,
        default=EstadoEnvioNelChoices.SIN_ENVIAR,
        db_index=True,
    )
    cune = models.CharField(_("CUNE"), max_length=100, blank=True, default="")
    trackid = models.CharField(_("track ID"), max_length=100, blank=True, default="")
    faclatam_peticion = models.ForeignKey(
        "inventory.FaclatamPeticion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="nomina_electronica_docs",
        verbose_name=_("petición Faclatam"),
    )
    response_respuesta = models.CharField(max_length=20, blank=True, default="")
    response_resultado = models.CharField(max_length=50, blank=True, default="")
    response_mensaje = models.TextField(blank=True, default="")
    reglas_rechazo = models.TextField(blank=True, default="")
    reglas_notificacion = models.TextField(blank=True, default="")
    enviado_en = models.DateTimeField(null=True, blank=True)
    usuario_envio = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="nomina_electronica_envios",
    )
    request_object = models.TextField(blank=True, default="")
    response_object = models.TextField(blank=True, default="")
    documento_xml = models.TextField(blank=True, default="")
    inc_folio = models.ForeignKey(
        "core.IncFolio",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="nomina_electronica_docs",
        verbose_name=_("folio DIAN"),
    )

    class Meta:
        app_label = "nomina"
        db_table = "nomina_electronica"
        verbose_name = _("nómina electrónica")
        verbose_name_plural = _("nóminas electrónicas")
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["prefijo", "numero"],
                name="nomina_electronica_prefijo_numero_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.prefijo}{self.numero} ({self.detalle_id})"


@auditlog.register()
class NominaElectronicaLog(TimestampedModel):
    nomina_electronica = models.ForeignKey(
        NominaElectronica,
        on_delete=models.CASCADE,
        related_name="logs",
        verbose_name=_("nómina electrónica"),
    )
    observaciones = models.TextField(_("observaciones"))

    class Meta:
        app_label = "nomina"
        db_table = "nomina_electronica_log"
        verbose_name = _("log nómina electrónica")
        verbose_name_plural = _("logs nómina electrónica")
        ordering = ["-created_at"]
