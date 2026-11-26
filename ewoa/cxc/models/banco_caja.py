"""Catálogos banco/caja y cuenta bancaria para recibos CxC."""

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    DescripcionActivoCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class BancoCaja(DescripcionActivoCreateUpdateMixin):
    """Banco o caja de referencia (descripción única)."""

    class Meta:
        app_label = "cxc"
        verbose_name = _("banco / caja")
        verbose_name_plural = _("bancos / cajas")
        db_table = "ttp_banco_caja"
        ordering = ["descripcion"]

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self) -> str:
        return self.descripcion

    def __repr__(self) -> str:
        return f"BancoCaja(id={self.pk}, descripcion={self.descripcion!r})"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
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


@auditlog.register()
class CuentaBancariaCaja(CreateUpdateMixin):
    """Cuenta asociada a un banco/caja; única por par banco + número de cuenta."""

    banco_caja = models.ForeignKey(
        BancoCaja,
        on_delete=models.RESTRICT,
        related_name="cuentas",
        verbose_name=_("banco / caja"),
    )
    numero_cuenta = models.CharField(
        _("número cuenta"), max_length=50, blank=True, default=""
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("cuenta bancaria / caja")
        verbose_name_plural = _("cuentas bancarias / caja")
        db_table = "ttp_cuenta_bancaria_caja"
        constraints = [
            models.UniqueConstraint(
                fields=("banco_caja", "numero_cuenta"),
                condition=~models.Q(numero_cuenta=""),
                name="cxc_uq_cuenta_banco_numero",
            ),
        ]
        ordering = ["banco_caja", "numero_cuenta"]

    def __str__(self) -> str:
        return f"{self.banco_caja} — {self.numero_cuenta}"

    def __repr__(self) -> str:
        return (
            f"CuentaBancariaCaja(id={self.pk}, banco_caja_id={self.banco_caja_id}, "
            f"numero_cuenta={self.numero_cuenta!r})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="banco_caja.descripcion", titulo="Banco / caja"),
            ExportarColumnaProp(llave="numero_cuenta", titulo="Número cuenta"),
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
                llave="banco_caja_descripcion", titulo="Banco / caja", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="numero_cuenta",
                titulo="Números de cuenta",
                tipo=str,
            ),
        ]
