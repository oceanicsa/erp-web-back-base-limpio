"""Parametrización contable CxP — ajuste al peso y anticipo proveedor."""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

CONCEPTOS_CXP_CAMPOS = (
    "cuenta_ajuste_al_peso",
    "cuenta_anticipo_proveedor",
)


@auditlog.register()
class ConfigConceptosCxpEmpresa(CreateUpdateMixin):
    """
    Cuentas PUC para egresos CxP (ajuste al peso y anticipo de proveedor).

    Tabla: ttp_config_conceptos_cxp_empresa (singleton por BD tenant).
    """

    registro_unico = models.BooleanField(
        default=True,
        editable=False,
        verbose_name=_("registro único"),
    )
    cuenta_ajuste_al_peso = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_cxp_ajuste_peso",
        verbose_name=_("cuenta ajuste al peso (CxP)"),
        null=True,
        blank=True,
    )
    cuenta_anticipo_proveedor = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_cxp_anticipo_proveedor",
        verbose_name=_("cuenta anticipo proveedor (CxP)"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_config_conceptos_cxp_empresa"
        verbose_name = _("config conceptos CxP empresa")
        verbose_name_plural = _("config conceptos CxP empresa")
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registro_unico"],
                name="uq_ttp_config_conceptos_cxp_singleton",
            ),
        ]
        permissions = [
            (
                "configconceptoscxpempresa_export",
                _("Exportar config conceptos CxP"),
            ),
            (
                "configconceptoscxpempresa_print",
                _("Imprimir config conceptos CxP"),
            ),
        ]

    def __str__(self) -> str:
        return "Conceptos CxP (empresa)"

    def _cuenta_payload(self, attr: str) -> dict:
        cuenta = getattr(self, attr, None)
        if cuenta is None:
            return {"cuenta_id": None, "cuenta_cod": None, "cuenta_desc": None}
        return {
            "cuenta_id": cuenta.pk,
            "cuenta_cod": getattr(cuenta, "cuenta_contable", "") or None,
            "cuenta_desc": getattr(cuenta, "descripcion", "") or None,
        }

    def serializar_api(self) -> dict:
        return {
            "ajuste_al_peso": self._cuenta_payload("cuenta_ajuste_al_peso"),
            "anticipo_proveedor": self._cuenta_payload("cuenta_anticipo_proveedor"),
        }

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="cuenta_ajuste_al_peso_id",
                titulo="Cuenta ajuste al peso (cartera pagos)",
            ),
            ExportarColumnaProp(
                llave="cuenta_anticipo_proveedor_id",
                titulo="Cuenta anticipo proveedor",
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="cuenta_ajuste_al_peso_cuenta",
                titulo="Cuenta ajuste al peso (cartera pagos)",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_anticipo_proveedor_cuenta",
                titulo="Cuenta anticipo proveedor",
                tipo=str,
            ),
        ]
