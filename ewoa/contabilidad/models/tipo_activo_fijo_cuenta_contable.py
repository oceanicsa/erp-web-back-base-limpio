"""Parametrización contable por tipo de activo fijo (compra / HU-AF-05).

Distinta del catálogo ``ctm_tipo_activo_fijo`` (tipos/reglas sync desde admin).
"""

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class TipoActivoFijoCuentaContable(CreateUpdateMixin):
    """
    Cuentas PUC de compra por tipo de activo fijo.

    Tabla: ``ctp_tipo_activo_fijo_cuenta_contable`` (BD empresa).
    Usada por el motor de inventario al contabilizar líneas AF en FC.
    """

    tipo_activo_fijo = models.OneToOneField(
        "contabilidad.ReglaDepreciacionActivoFijo",
        on_delete=models.CASCADE,
        related_name="parametrizacion_contable",
        verbose_name=_("tipo de activo fijo"),
    )
    cuenta_contable_activo = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="tipos_activo_fijo_cuenta_activo",
        verbose_name=_("cuenta contable activo"),
    )
    cuenta_contable_iva = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="tipos_activo_fijo_cuenta_iva",
        verbose_name=_("cuenta contable IVA"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_tipo_activo_fijo_cuenta_contable"
        verbose_name = _("parametrización contable tipo activo fijo")
        verbose_name_plural = _("parametrizaciones contables tipo activo fijo")
        ordering = ["tipo_activo_fijo__codigo"]
        permissions = [
            (
                "tipoactivofijocuentacontable_export",
                _("Exportar parametrización contable tipo activo fijo"),
            ),
            (
                "tipoactivofijocuentacontable_print",
                _("Imprimir parametrización contable tipo activo fijo"),
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Param tipo AF {self.tipo_activo_fijo_id} → "
            f"{self.cuenta_contable_activo_id}/{self.cuenta_contable_iva_id}"
        )

    @property
    def tipo_activo_fijo_codigo(self) -> str:
        return getattr(self.tipo_activo_fijo, "codigo", "") or ""

    @property
    def tipo_activo_fijo_desc(self) -> str:
        return getattr(self.tipo_activo_fijo, "descripcion", "") or ""

    def _cuenta_campo(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "cuenta_contable", "") if cuenta else ""

    def _cuenta_desc(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "descripcion", "") if cuenta else ""

    @property
    def cuenta_contable_activo_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_activo")

    @property
    def cuenta_contable_activo_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_activo")

    @property
    def cuenta_contable_iva_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_iva")

    @property
    def cuenta_contable_iva_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_iva")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="tipo_activo_fijo_codigo",
                titulo="Código tipo",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="tipo_activo_fijo_desc",
                titulo="Tipo de activo fijo",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_activo_cuenta",
                titulo="Cuenta activo",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_activo_desc",
                titulo="Descripción cuenta activo",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_iva_cuenta",
                titulo="Cuenta IVA",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_iva_desc",
                titulo="Descripción cuenta IVA",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_activo_fijo_codigo",
                titulo="Código tipo de activo",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_activo_cuenta",
                titulo="Cuenta contable activo",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_iva_cuenta",
                titulo="Cuenta contable IVA",
                tipo=str,
            ),
        ]
