"""Consecutivo de nota de crédito por bodega (CxC)."""

from typing import List

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.bodega import Bodega


@auditlog.register()
class ConsecutivoNotaCreditoCxc(CreateUpdateMixin):
    """Un consecutivo por bodega; al eliminar la bodega se elimina el registro (CASCADE)."""

    bodega = models.OneToOneField(
        Bodega,
        on_delete=models.CASCADE,
        related_name="cxc_consecutivos_nota_credito",
        verbose_name=_("bodega"),
    )
    consecutivo = models.IntegerField(
        _("consecutivo"),
        default=0,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("consecutivo nota crédito CxC")
        verbose_name_plural = _("consecutivos nota crédito CxC")
        db_table = "ccc_consecutivo_nota_credito"

    def __str__(self) -> str:
        return f"{self.bodega_id}: {self.consecutivo}"

    def __repr__(self) -> str:
        return f"ConsecutivoNotaCreditoCxc(id={self.pk}, bodega_id={self.bodega_id})"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="bodega.descripcion", titulo="Bodega"),
            ExportarColumnaProp(llave="bodega.prefijo", titulo="Prefijo bodega"),
            ExportarColumnaProp(llave="consecutivo", titulo="Consecutivo"),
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
                llave="bodega_descripcion", titulo="Bodega", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="consecutivo", titulo="Consecutivo", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]
