from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.inventory.models.bodega import Bodega


class PosMonederoApertura(models.Model):
    """Trazabilidad de cada intento de apertura del cajón monedero (POS)."""

    ORIGEN_APERTURA_DIA = "apertura_dia"
    ORIGEN_PAGO_POS = "pago_pos"
    ORIGEN_WIZARD_CONFIGURACION = "wizard_configuracion"
    ORIGEN_CHOICES = (
        (ORIGEN_APERTURA_DIA, _("Apertura de día")),
        (ORIGEN_PAGO_POS, _("Pago POS")),
        (ORIGEN_WIZARD_CONFIGURACION, _("Configuración impresoras")),
    )

    MODO_PULSO = "pulso"
    MODO_TICKET_PRUEBA = "ticket_prueba"
    MODO_CHOICES = (
        (MODO_PULSO, _("Pulso cajón")),
        (MODO_TICKET_PRUEBA, _("Ticket de prueba")),
    )

    usuario = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pos_monedero_aperturas",
        verbose_name=_("usuario"),
    )
    bodega = models.ForeignKey(
        to=Bodega,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pos_monedero_aperturas",
        verbose_name=_("bodega"),
    )
    control_diario = models.ForeignKey(
        to="pos.PosControlDiario",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="monedero_aperturas",
        verbose_name=_("control diario"),
    )
    origen = models.CharField(
        _("origen"),
        max_length=40,
        choices=ORIGEN_CHOICES,
        db_index=True,
    )
    modo_envio = models.CharField(
        _("modo de envío"),
        max_length=20,
        choices=MODO_CHOICES,
        default=MODO_PULSO,
    )
    enviado = models.BooleanField(_("enviado a impresora"), default=False)
    motivo = models.CharField(
        _("motivo / resultado"),
        max_length=64,
        blank=True,
        default="",
    )
    impresora_id = models.PositiveBigIntegerField(
        _("ID impresora PrintNode"),
        null=True,
        blank=True,
    )
    monedero_pin = models.PositiveSmallIntegerField(
        _("pin monedero"),
        null=True,
        blank=True,
    )
    print_job_id = models.CharField(
        _("ID trabajo PrintNode"),
        max_length=64,
        blank=True,
        default="",
    )
    detalle = models.JSONField(_("detalle"), default=dict, blank=True)
    created_at = models.DateTimeField(
        _("fecha y hora"), auto_now_add=True, db_index=True
    )

    class Meta:
        app_label = "pos"
        db_table = "pos_monedero_apertura"
        verbose_name = _("apertura monedero POS")
        verbose_name_plural = _("aperturas monedero POS")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["bodega", "created_at"]),
            models.Index(fields=["origen", "created_at"]),
        ]

    def __str__(self) -> str:
        bodega = self.bodega_id or "—"
        return f"Monedero {self.origen} bodega={bodega} enviado={self.enviado}"
