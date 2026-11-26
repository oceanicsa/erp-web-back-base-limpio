"""Historial de correos de campaña. Fuente del consumo mensual y de la idempotencia."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel


class EnvioMarketing(MarketingBaseModel):
    """
    Un correo de campaña por cliente.

    periodo_clave identifica el ciclo al que pertenece el envío (por ejemplo el año
    del cumpleaños o el mes de inactividad). Junto con regla y tercero forma una
    llave única que impide enviar dos veces lo mismo si el job se repite.
    """

    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.CASCADE,
        related_name="envios_marketing",
        verbose_name=_("cliente"),
    )
    regla = models.ForeignKey(
        "marketing.ReglaCampania",
        on_delete=models.PROTECT,
        related_name="envios",
        verbose_name=_("regla"),
    )
    cupon = models.ForeignKey(
        "marketing.Cupon",
        on_delete=models.SET_NULL,
        related_name="envios",
        null=True,
        blank=True,
        verbose_name=_("cupón"),
    )
    email = models.EmailField(_("correo destino"))
    asunto = models.CharField(_("asunto"), max_length=200)
    periodo_clave = models.CharField(
        _("clave de periodo"),
        max_length=100,
        help_text=_("Identifica el ciclo de la campaña para evitar envíos duplicados."),
    )
    exito = models.BooleanField(_("enviado con éxito"), default=False, db_index=True)
    message_id = models.CharField(
        _("id del mensaje"),
        max_length=255,
        blank=True,
        db_index=True,
    )
    error = models.TextField(_("error"), blank=True)
    entregado_en = models.DateTimeField(_("entregado en"), null=True, blank=True)
    abierto_en = models.DateTimeField(_("abierto en"), null=True, blank=True)
    abierto_veces = models.PositiveIntegerField(_("aperturas"), default=0)
    clic_en = models.DateTimeField(_("clic en"), null=True, blank=True)
    clic_veces = models.PositiveIntegerField(_("clics"), default=0)
    es_excedente = models.BooleanField(
        _("envío excedente"),
        default=False,
        help_text=_("Correo enviado por encima del cupo incluido en el plan."),
    )
    token_seguimiento = models.CharField(
        _("token de seguimiento"),
        max_length=64,
        blank=True,
        null=True,
        unique=True,
        db_index=True,
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("envío de campaña")
        verbose_name_plural = _("envíos de campaña")
        db_table = "mkt_envio_marketing"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["regla", "tercero", "periodo_clave"],
                condition=models.Q(exito=True),
                name="mkt_envio_unico_por_periodo_exito",
            )
        ]
        indexes = [
            models.Index(
                fields=["exito", "created_at"], name="mkt_envio_exito_creado_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.email} - {self.asunto}"

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.marketing.export_columns import columnas_envio

        return columnas_envio()
