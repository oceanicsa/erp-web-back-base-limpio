"""Parametrización de retenciones por gasto individual (catálogo)."""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

CUENTAS_API = (
    "cuenta_retefuente_declarante",
    "cuenta_retefuente_no_declarante",
    "cuenta_reteica_declarante",
    "cuenta_reteica_no_declarante",
)


@auditlog.register()
class GastoRetencionCuentaContable(CreateUpdateMixin):
    """
    Concepto + cuentas PUC de retención por gasto del catálogo (1:1).

    Tabla: ttp_gasto_retencion_cuenta_contable (BD empresa).
    Las tarifas % se leen del concepto; no se almacenan aquí.
    Sin registro → el motor omite retención automática (no rompe el flujo).
    """

    gasto = models.OneToOneField(
        "inventory.Gasto",
        on_delete=models.CASCADE,
        related_name="retencion_cuenta_contable_param",
        verbose_name=_("gasto"),
    )
    concepto_retencion = models.ForeignKey(
        "contabilidad.ConceptoRetencion",
        on_delete=models.PROTECT,
        related_name="parametrizaciones_gasto",
        verbose_name=_("concepto de retención"),
        help_text=_(
            "Catálogo admin (réplica). Las tarifas % se leen del concepto; "
            "no son editables en esta parametrización."
        ),
    )
    cuenta_retefuente_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="gasto_ret_rf_decl",
        verbose_name=_("cuenta retefuente declarante"),
    )
    cuenta_retefuente_no_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="gasto_ret_rf_no_decl",
        verbose_name=_("cuenta retefuente no declarante"),
    )
    cuenta_reteica_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="gasto_ret_ri_decl",
        verbose_name=_("cuenta reteica declarante"),
    )
    cuenta_reteica_no_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="gasto_ret_ri_no_decl",
        verbose_name=_("cuenta reteica no declarante"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_gasto_retencion_cuenta_contable"
        verbose_name = _("gasto retención cuenta contable")
        verbose_name_plural = _("gastos retenciones cuentas contables")
        ordering = ["gasto_id"]
        indexes = [
            models.Index(fields=["activo"], name="idx_ttp_gasto_ret_activo"),
            models.Index(fields=["created_at"], name="idx_ttp_gasto_ret_created"),
        ]
        permissions = [
            (
                "gastoretencioncuentacontable_export",
                _("Exportar gastos retenciones cuentas"),
            ),
            (
                "gastoretencioncuentacontable_print",
                _("Imprimir gastos retenciones cuentas"),
            ),
        ]

    def __str__(self) -> str:
        return f"Gasto ret {self.gasto_id} → concepto {self.concepto_retencion_id}"

    @property
    def gasto_codigo(self) -> str:
        return getattr(self.gasto, "codigo", "") or ""

    @property
    def gasto_nombre(self) -> str:
        return getattr(self.gasto, "nombre", "") or ""

    @property
    def gasto_categoria_nombre(self) -> str:
        return self.gasto.categoria_nombre

    @property
    def concepto_retencion_desc(self) -> str:
        return getattr(self.concepto_retencion, "concepto", "") or ""

    def _cuenta_codigo(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "cuenta_contable", "") if cuenta else ""

    def _cuenta_desc(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "descripcion", "") if cuenta else ""

    @property
    def cuenta_retefuente_declarante_cuenta(self) -> str:
        return self._cuenta_codigo("cuenta_retefuente_declarante")

    @property
    def cuenta_retefuente_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_retefuente_declarante")

    @property
    def cuenta_retefuente_no_declarante_cuenta(self) -> str:
        return self._cuenta_codigo("cuenta_retefuente_no_declarante")

    @property
    def cuenta_retefuente_no_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_retefuente_no_declarante")

    @property
    def cuenta_reteica_declarante_cuenta(self) -> str:
        return self._cuenta_codigo("cuenta_reteica_declarante")

    @property
    def cuenta_reteica_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_reteica_declarante")

    @property
    def cuenta_reteica_no_declarante_cuenta(self) -> str:
        return self._cuenta_codigo("cuenta_reteica_no_declarante")

    @property
    def cuenta_reteica_no_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_reteica_no_declarante")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="gasto_codigo", titulo="Código", ancho_porcentaje=10
            ),
            ExportarColumnaProp(
                llave="gasto_nombre", titulo="Gasto", ancho_porcentaje=16
            ),
            ExportarColumnaProp(
                llave="gasto_categoria_nombre",
                titulo="Categoría",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="concepto_retencion_desc",
                titulo="Concepto retención",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="cuenta_retefuente_declarante_cuenta",
                titulo="RF declarante",
                ancho_porcentaje=11,
            ),
            ExportarColumnaProp(
                llave="cuenta_retefuente_no_declarante_cuenta",
                titulo="RF no declarante",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cuenta_reteica_declarante_cuenta",
                titulo="RI declarante",
                ancho_porcentaje=11,
            ),
            ExportarColumnaProp(
                llave="cuenta_reteica_no_declarante_cuenta",
                titulo="RI no declarante",
                ancho_porcentaje=14,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="gasto_codigo", titulo="Código gasto", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="concepto_retencion",
                titulo="Concepto retención (id)",
                tipo=int,
            ),
        ]
