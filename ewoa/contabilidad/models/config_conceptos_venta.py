"""Parametrización contable de conceptos de venta (propina, bolsa, domicilio, flete)."""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

CONCEPTOS_VENTA_CAMPOS = (
    "cuenta_propina",
    "cuenta_bolsa",
    "cuenta_domicilio",
    "cuenta_flete",
    "cuenta_ajuste_al_peso",
    "cuenta_anticipo_cliente",
)


@auditlog.register()
class ConfigConceptosVentaEmpresa(CreateUpdateMixin):
    """
    Cuentas PUC globales para conceptos adicionales en documentos de venta.

    Tabla: ttp_config_conceptos_venta_empresa (singleton por BD tenant).
    """

    registro_unico = models.BooleanField(
        default=True,
        editable=False,
        verbose_name=_("registro único"),
    )
    cuenta_propina = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_venta_propina",
        verbose_name=_("cuenta propina"),
        null=True,
        blank=True,
    )
    cuenta_bolsa = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_venta_bolsa",
        verbose_name=_("cuenta bolsa"),
        null=True,
        blank=True,
    )
    cuenta_domicilio = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_venta_domicilio",
        verbose_name=_("cuenta domicilio"),
        null=True,
        blank=True,
    )
    cuenta_flete = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_venta_flete",
        verbose_name=_("cuenta flete"),
        null=True,
        blank=True,
    )
    cuenta_ajuste_al_peso = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_venta_ajuste_peso",
        verbose_name=_("cuenta ajuste al peso (cartera)"),
        null=True,
        blank=True,
    )
    cuenta_anticipo_cliente = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_conceptos_venta_anticipo_cliente",
        verbose_name=_("cuenta anticipo cliente (cartera)"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_config_conceptos_venta_empresa"
        verbose_name = _("config conceptos venta empresa")
        verbose_name_plural = _("config conceptos venta empresa")
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registro_unico"],
                name="uq_ttp_config_conceptos_venta_singleton",
            ),
        ]
        permissions = [
            (
                "configconceptosventaempresa_export",
                _("Exportar config conceptos venta"),
            ),
            (
                "configconceptosventaempresa_print",
                _("Imprimir config conceptos venta"),
            ),
        ]

    def __str__(self) -> str:
        return "Conceptos de venta (empresa)"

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
            "propina": self._cuenta_payload("cuenta_propina"),
            "bolsa": self._cuenta_payload("cuenta_bolsa"),
            "domicilio": self._cuenta_payload("cuenta_domicilio"),
            "flete": self._cuenta_payload("cuenta_flete"),
            "ajuste_al_peso": self._cuenta_payload("cuenta_ajuste_al_peso"),
            "anticipo_cliente": self._cuenta_payload("cuenta_anticipo_cliente"),
        }

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="cuenta_propina_id", titulo="Cuenta propina"),
            ExportarColumnaProp(llave="cuenta_bolsa_id", titulo="Cuenta bolsa"),
            ExportarColumnaProp(llave="cuenta_domicilio_id", titulo="Cuenta domicilio"),
            ExportarColumnaProp(llave="cuenta_flete_id", titulo="Cuenta flete"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="cuenta_propina_cuenta", titulo="Cuenta propina", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_bolsa_cuenta", titulo="Cuenta bolsa", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_domicilio_cuenta", titulo="Cuenta domicilio", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_flete_cuenta", titulo="Cuenta flete", tipo=str
            ),
        ]
