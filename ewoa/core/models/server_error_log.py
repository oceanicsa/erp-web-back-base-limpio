"""
Registro de errores no controlados (típicamente 500).

La tabla ``core_servererrorlog`` se crea con las migraciones de **erp-web-admin-back**
(``migrate`` sobre la BD del admin). El ERP solo necesita que
``settings.SERVER_ERROR_LOG_DATABASE`` apunte a esa misma base (normalmente el alias
``default`` del ERP ya es la BD admin).
"""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class ServerErrorLog(models.Model):
    """
    Fila append-only con datos mínimos para diagnosticar fallos en producción.
    No incluye body de petición ni datos sensibles por defecto.
    """

    created_at = models.DateTimeField(_("creado en"), auto_now_add=True, db_index=True)
    path = models.CharField(_("ruta"), max_length=2048, blank=True, default="")
    method = models.CharField(_("método"), max_length=16, blank=True, default="")
    query_string = models.CharField(_("query"), max_length=2048, blank=True, default="")
    remote_addr = models.CharField(_("IP"), max_length=45, blank=True, default="")
    user_id = models.IntegerField(_("usuario (id)"), null=True, blank=True)
    empresa_id = models.IntegerField(_("empresa (id)"), null=True, blank=True)
    exception_type = models.CharField(
        _("tipo de excepción"), max_length=255, blank=True, default=""
    )
    exception_message = models.TextField(_("mensaje"), blank=True, default="")
    traceback_text = models.TextField(_("traceback"), blank=True, default="")

    class Meta:
        verbose_name = _("registro de error de servidor")
        verbose_name_plural = _("registros de error de servidor")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.created_at} {self.method} {self.path[:80]} {self.exception_type}"

    @classmethod
    def default_db_alias(cls) -> str:
        return getattr(settings, "SERVER_ERROR_LOG_DATABASE", "default")
