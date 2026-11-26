"""Auditoría de ejecuciones de verificación / corrección de saldos CxC."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class CxcVerificacionSaldoEjecucion(models.Model):
    """
    Registro por cada llamada a verificar (y opcionalmente corregir) saldos CxC.
    Vive en la BD de la empresa; no sustituye el detalle devuelto por la función SQL.
    """

    created_at = models.DateTimeField(_("fecha registro"), auto_now_add=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cxc_verificaciones_saldo",
        verbose_name=_("usuario"),
    )
    anio = models.PositiveSmallIntegerField(_("año período"))
    mes = models.PositiveSmallIntegerField(_("mes período"))
    modo_corregir = models.BooleanField(_("modo corregir"), default=False)
    documentos_revisados = models.PositiveIntegerField(
        _("documentos revisados"), default=0
    )
    documentos_corregidos = models.PositiveIntegerField(
        _("documentos corregidos o con diferencia"),
        default=0,
    )
    filtros_documento_ids = models.JSONField(
        _("filtro ids documento"),
        null=True,
        blank=True,
        default=None,
    )
    detalle = models.JSONField(_("detalle diferencias"), default=list)
    detalle_registros_truncados = models.BooleanField(
        _("detalle persistido truncado"),
        default=False,
        help_text=_(
            "Si True, detalle solo incluye las primeras filas; ver detalle_cantidad_total."
        ),
    )
    detalle_cantidad_total = models.PositiveIntegerField(
        _("total de filas de detalle (si se truncó)"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("verificación saldo CxC")
        verbose_name_plural = _("verificaciones saldo CxC")
        db_table = "cce_verificacion_saldo_cxc_ejecucion"
        ordering = ("-id",)

    def __str__(self) -> str:
        accion = _("Corrección") if self.modo_corregir else _("Verificación")
        usuario_txt = f" (user={self.usuario_id})" if self.usuario_id else ""
        return f"{accion} CxC {self.anio}-{self.mes:02d}{usuario_txt}"
