"""Historial de envíos a ERP Pyme."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.contabilidad.constants.erp_pyme_integracion import (
    EN_PROCESO,
    ENVIADO_OK,
    ERROR_ENVIO,
    PENDIENTE_ENVIO,
)


class ErpPymeEnvio(models.Model):
    """Registro de cada intento de envío a la pasarela ERP Pyme."""

    origen = models.CharField(_("origen"), max_length=20, db_index=True)
    documento_id = models.BigIntegerField(_("ID documento origen"), db_index=True)
    prefijo = models.CharField(_("prefijo"), max_length=20, blank=True, default="")
    numero_documento = models.CharField(
        _("número documento"), max_length=30, blank=True, default=""
    )
    tipo_documento_codigo = models.CharField(
        _("código tipo documento"),
        max_length=20,
        blank=True,
        default="",
    )
    tipo_documento_descripcion = models.CharField(
        _("descripción tipo documento"),
        max_length=120,
        blank=True,
        default="",
    )
    estado = models.SmallIntegerField(
        _("estado envío"),
        default=PENDIENTE_ENVIO,
        db_index=True,
    )
    uuid_pasarela = models.CharField(
        _("UUID pasarela ERP Pyme"),
        max_length=64,
        blank=True,
        default="",
        db_index=True,
    )
    numero_documento_oceanic = models.CharField(
        _("número documento Oceanic"),
        max_length=60,
        blank=True,
        default="",
    )
    documento_id_oceanic = models.BigIntegerField(
        _("ID documento Oceanic"),
        null=True,
        blank=True,
    )
    mensaje = models.TextField(_("resultado o error"), blank=True, default="")
    payload_envio = models.JSONField(
        _("body enviado a Oceanic"),
        default=dict,
        blank=True,
    )
    respuesta_api = models.JSONField(_("respuesta API"), default=dict, blank=True)
    fecha_envio = models.DateTimeField(_("fecha/hora envío"), auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_erp_pyme_envio"
        verbose_name = _("envío ERP Pyme")
        verbose_name_plural = _("envíos ERP Pyme")
        ordering = ["-fecha_envio", "-id"]
        indexes = [
            models.Index(fields=["origen", "documento_id"]),
            models.Index(fields=["-fecha_envio"]),
        ]

    def __str__(self) -> str:
        return (
            f"ErpPymeEnvio({self.origen}:{self.documento_id} "
            f"{self.prefijo}-{self.numero_documento} estado={self.estado})"
        )

    @property
    def enviado_correctamente(self) -> bool:
        return self.estado == ENVIADO_OK

    @property
    def estado_display(self) -> str:
        from ewoa.contabilidad.constants.erp_pyme_integracion import (
            ESTADO_ENVIO_DISPLAY,
        )

        return ESTADO_ENVIO_DISPLAY.get(self.estado, str(self.estado))
