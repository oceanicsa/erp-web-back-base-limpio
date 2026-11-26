from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog

from .mixins import CodigoDescripcionModelUnico


@auditlog.register()
class UnidadDeNegocio(CodigoDescripcionModelUnico):

    class Meta:
        app_label = "core"
        verbose_name = _("unidad de negocio")
        verbose_name_plural = _("unidades de negocio")

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)
