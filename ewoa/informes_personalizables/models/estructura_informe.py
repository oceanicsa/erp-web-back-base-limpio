from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.informes_personalizables.catalogo import layout_pdf_default


class TablaBaseChoices(models.TextChoices):
    TERCEROS = "terceros", _("Terceros")
    PRODUCTOS = "productos", _("Productos")
    FORMAS_PAGO = "formas_pago", _("Formas de pago")
    FACTURAS_VENTA = "facturas_venta", _("Facturas de venta")
    FACTURAS_COMPRA = "facturas_compra", _("Facturas de compra")


class EstructuraInforme(CreateUpdateMixin):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="estructuras_informe",
        verbose_name=_("usuario"),
    )
    nombre = models.CharField(_("nombre"), max_length=150)
    tabla_base = models.CharField(
        _("tabla base"),
        max_length=32,
        choices=TablaBaseChoices.choices,
    )
    campos = models.JSONField(_("campos"), default=list)
    filtros_habilitados = models.JSONField(_("filtros habilitados"), default=list)
    filtros_default = models.JSONField(_("filtros por defecto"), default=dict)
    layout_pdf = models.JSONField(_("layout PDF"), default=layout_pdf_default)
    ultima_ejecucion_at = models.DateTimeField(
        _("última ejecución"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "informes_personalizables"
        db_table = "inf_estructura_informe"
        verbose_name = _("estructura de informe")
        verbose_name_plural = _("estructuras de informe")
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["usuario", "nombre"],
                condition=models.Q(activo=True),
                name="uniq_estructura_informe_usuario_nombre_activo",
            )
        ]

    def __str__(self) -> str:
        return f"{self.nombre} ({self.tabla_base})"

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return []
