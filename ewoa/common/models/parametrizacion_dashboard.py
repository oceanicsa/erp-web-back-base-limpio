from django.db import models
from django.utils.translation import gettext_lazy as _


class ParametrizacionDashboard(models.Model):
    """
    Excepciones de visibilidad de widgets del dashboard por empresa (BD tenant).

    Sin fila para un ``codigo`` → widget visible.
    ``visualizar=False`` → oculto en el front (estado desactivado, sin mostrar datos).
    """

    codigo = models.CharField(
        _("código widget"),
        max_length=64,
        unique=True,
    )
    visualizar = models.BooleanField(
        _("visualizar"),
        default=True,
    )
    activo = models.BooleanField(_("activo"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "common"
        db_table = "ttp_parametrizacion_dashboard"
        verbose_name = _("parametrización dashboard")
        verbose_name_plural = _("parametrizaciones dashboard")
        ordering = ("codigo",)

    def __str__(self) -> str:
        return f"{self.codigo} ({'visible' if self.visualizar else 'oculto'})"
