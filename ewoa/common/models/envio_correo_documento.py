"""
Registro de envíos de correo con PDF de documentos (excluye canal electrónico DIAN).
"""

from django.db import models
from django.utils.translation import gettext_lazy as _


class OrigenEnvioCorreoDocumentoChoices(models.TextChoices):
    INVENTARIO = "inventario", _("Inventario")
    CXC = "cxc", _("CxC")
    CXP = "cxp", _("CxP")
    POS = "pos", _("POS")
    CONTABILIDAD = "contabilidad", _("Contabilidad")
    NOMINA = "nomina", _("Nómina")


class EnvioCorreoDocumento(models.Model):
    """
    Un envío exitoso cuenta contra el cupo mensual (no envíos electrónicos DIAN).
    """

    id = models.BigAutoField(primary_key=True)
    origen = models.CharField(
        _("origen"),
        max_length=20,
        choices=OrigenEnvioCorreoDocumentoChoices.choices,
        db_index=True,
    )
    referencia_id = models.BigIntegerField(_("id referencia"), db_index=True)
    cantidad_destinatarios = models.PositiveSmallIntegerField(
        _("destinatarios"),
        default=1,
    )
    exito = models.BooleanField(_("éxito"), default=True)
    created_at = models.DateTimeField(_("fecha"), auto_now_add=True, db_index=True)

    class Meta:
        app_label = "common"
        db_table = "cmn_envio_correo_documento"
        verbose_name = _("envío correo documento")
        verbose_name_plural = _("envíos correo documento")
        indexes = [
            models.Index(
                fields=["exito", "created_at"],
                name="cmn_env_corr_exito_fec_idx",
            ),
        ]
