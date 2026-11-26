from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog

from .mixins import CodigoDescripcionModelUnico


@auditlog.register()
class Concepto(CodigoDescripcionModelUnico):

    class Meta:
        app_label = "core"
        verbose_name = _("concepto")
        verbose_name_plural = _("conceptos")

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)
