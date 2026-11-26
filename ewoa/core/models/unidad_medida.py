import uuid
from typing import List

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Case, IntegerField, Value, When
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

from .mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionCreateUpdateMixin,
    CodigoDescripcionModel,
)


@auditlog.register()
class UnidadDeMedidaDian(CodigoDescripcionModel):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    faclatam_id = models.IntegerField(validators=[MinValueValidator(1)])
    descripcion = models.CharField(
        _("descripción"), max_length=250, null=False, blank=False
    )


class UnidadDeMedidaQuerySet(models.QuerySet):
    def order_by_descripcion(self, descending: bool = False):
        """UND siempre primero; resto alfabético sin distinguir mayúsculas."""
        queryset = self.annotate(
            _und_primero=Case(
                When(codigo__iexact="UND", then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        descripcion_sort = (
            Lower("descripcion").desc() if descending else Lower("descripcion")
        )
        return queryset.order_by("_und_primero", descripcion_sort)


@auditlog.register()
class UnidadDeMedida(CodigoDescripcionCreateUpdateMixin):
    objects = UnidadDeMedidaQuerySet.as_manager()

    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    codigo = models.SlugField(_("código"), max_length=50, unique=True)

    dian_unidad = models.ForeignKey(
        UnidadDeMedidaDian,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unidades_de_medida",
    )

    class Meta:
        app_label = "core"
        verbose_name = _("unidad de medida")
        verbose_name_plural = _("unidades de medida")
        ordering = ["descripcion"]
        db_table = "inp_unidad_medida"
        indexes = [
            models.Index(fields=["dian_unidad"]),
        ]

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha creación", es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo="Fecha actualización", es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
        ]
