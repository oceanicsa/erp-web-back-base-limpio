"""
Parametrización contable por tipo de inventario y clase de documento INV.
"""

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.constants.herencia_clase_documento_contable import (
    CLASE_BASE_CUENTA_CONTABILIDAD,
    CLASES_NOTA_CONTABILIDAD,
    CLASES_NOTA_CREDITO_CONTABILIDAD,
    CLASES_NOTA_DEBITO_CONTABILIDAD,
    CLASES_PARAMETRIZABLES_CONTABILIDAD,
    clase_documento_cuenta_base,
    es_nota_contabilidad,
    es_nota_credito_contabilidad,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.utils.naturaleza_contable import naturaleza_opuesta
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

CLASES_DOCUMENTO_INVENTARIO_VALIDAS = frozenset(
    TipoDocumentoConstants.get_clase_naturaleza_rules().keys()
)

CLASES_TIPO_INVENTARIO_PARAMETRIZABLES = CLASES_PARAMETRIZABLES_CONTABILIDAD
_CLASE_BASE_CUENTA_TIPO_INVENTARIO = CLASE_BASE_CUENTA_CONTABILIDAD
CLASES_NOTA_CREDITO_TIPO_INVENTARIO = CLASES_NOTA_CREDITO_CONTABILIDAD
CLASES_NOTA_DEBITO_TIPO_INVENTARIO = CLASES_NOTA_DEBITO_CONTABILIDAD
CLASES_NOTA_TIPO_INVENTARIO = CLASES_NOTA_CONTABILIDAD

TEXTO_REGLA_NOTAS_TIPO_INVENTARIO = (
    "Nota Crédito (devoluciones): invierte la naturaleza contable (Débito↔Crédito) "
    "de Impuestos e Inventario/Costo del documento base (Factura Venta o Factura "
    "Compra), conservando las mismas cuentas; el ingreso usa la cuenta puente de "
    "Devoluciones parametrizada en Factura Venta. Nota Débito (descuentos): "
    "repite la misma naturaleza y las mismas cuentas del documento base; el "
    "ingreso usa la cuenta puente de Descuentos parametrizada en Factura Venta "
    "(opcional, no sembrada en BD en blanco). La dirección sobre cada puente "
    "sigue NC-invierte / ND-repite respecto al ingreso del documento base."
)


def clase_documento_cuenta_tipo_inventario(clase_documento: int) -> int:
    """Clase cuya parametrización PUC de tipo inventario se usa.

    NC/ND heredan FV/FC. Documento Soporte y su Nota de Ajuste heredan FC.
    """
    return clase_documento_cuenta_base(clase_documento)


def es_nota_tipo_inventario(clase_documento: int) -> bool:
    return es_nota_contabilidad(clase_documento)


def es_nota_venta_tipo_inventario(clase_documento: int) -> bool:
    """
    NC/ND sobre Factura Venta (ingreso → cuenta puente).
    """
    return clase_documento_cuenta_tipo_inventario(clase_documento) == (
        TipoDocumentoConstants.CLASE_FACTURA_VENTA
    ) and es_nota_tipo_inventario(clase_documento)


def naturaleza_inventario_por_clase(clase_documento: int) -> str:
    """Naturaleza del movimiento de Inventario.

    Base: FV → Crédito (salida); FC → Débito (entrada).
    NC invierte; ND repite.
    """
    clase = int(clase_documento)
    clase_base = clase_documento_cuenta_tipo_inventario(clase)
    if clase_base == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        naturaleza_base = DebitoCreditoChoices.CREDITO
    elif clase_base == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
        naturaleza_base = DebitoCreditoChoices.DEBITO
    else:
        raise ValueError(
            f"Clase de documento sin naturaleza de inventario: {clase_documento}"
        )
    if es_nota_credito_contabilidad(clase):
        return naturaleza_opuesta(naturaleza_base)
    return naturaleza_base


def naturaleza_costo_venta_por_clase(clase_documento: int) -> str:
    """Naturaleza del Costo de venta.

    Base (FV): Débito. NC invierte; ND repite. Solo aplica familia FV.
    """
    clase = int(clase_documento)
    clase_base = clase_documento_cuenta_tipo_inventario(clase)
    if clase_base != TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        raise ValueError(
            f"Costo de venta no aplica para clase de documento: {clase_documento}"
        )
    naturaleza_base = DebitoCreditoChoices.DEBITO
    if es_nota_credito_contabilidad(clase):
        return naturaleza_opuesta(naturaleza_base)
    return naturaleza_base


@auditlog.register()
class TipoInventarioCuentaContable(CreateUpdateMixin):
    """Cuentas PUC asociadas a un tipo de inventario para una clase de documento.

    Tabla: inp_tipo_inventario_cuenta_contable (BD empresa).
    """

    tipo_inventario = models.ForeignKey(
        "inventory.TipoDeInventario",
        on_delete=models.CASCADE,
        related_name="cuentas_contables",
        verbose_name=_("tipo de inventario"),
    )
    clase_documento = models.SmallIntegerField(_("clase de documento"))
    cuenta_contable_proceso = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="tipos_inventario_cuenta_proceso",
        verbose_name=_("cuenta contable proceso"),
        null=True,
        blank=True,
    )
    cuenta_contable_devoluciones_descuentos = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="tipos_inventario_cuenta_devoluciones_descuentos",
        verbose_name=_("cuenta contable devoluciones"),
        null=True,
        blank=True,
        help_text=_(
            "Cuenta puente para Notas Crédito de venta (devoluciones): el ingreso "
            "(proceso/ventas) nunca se asienta directo en NC."
        ),
    )
    cuenta_contable_descuentos = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="tipos_inventario_cuenta_descuentos",
        verbose_name=_("cuenta contable descuentos"),
        null=True,
        blank=True,
        help_text=_(
            "Cuenta puente para Notas Débito de venta (descuentos). Parametrización "
            "individual; no se siembra en BD en blanco. Si está vacía, la ND "
            "usa la cuenta de devoluciones por compatibilidad."
        ),
    )
    cuenta_contable_ibua = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="tipos_inventario_cuenta_ibua",
        verbose_name=_("cuenta contable IBUA"),
        null=True,
        blank=True,
    )
    cuenta_contable_icui = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="tipos_inventario_cuenta_icui",
        verbose_name=_("cuenta contable ICUI"),
        null=True,
        blank=True,
    )
    cuenta_contable_licor = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="tipos_inventario_cuenta_licor",
        verbose_name=_("cuenta contable licor"),
        null=True,
        blank=True,
    )
    cuenta_contable_cigarrillo = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="tipos_inventario_cuenta_cigarrillo",
        verbose_name=_("cuenta contable cigarrillo"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "inp_tipo_inventario_cuenta_contable"
        verbose_name = _("tipo inventario cuenta contable")
        verbose_name_plural = _("tipos inventario cuentas contables")
        ordering = ["tipo_inventario_id", "clase_documento"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_inventario", "clase_documento"],
                name="uq_inp_tipo_inv_cuenta_ti_clase",
            ),
        ]
        permissions = [
            (
                "tipoinventariocuentacontable_export",
                _("Exportar tipos inventario cuentas"),
            ),
            (
                "tipoinventariocuentacontable_print",
                _("Imprimir tipos inventario cuentas"),
            ),
        ]

    def __str__(self) -> str:
        return (
            f"TI {self.tipo_inventario_id} / clase {self.clase_documento} "
            f"→ {self.cuenta_contable_proceso_id}"
        )

    @property
    def tipo_inventario_desc(self) -> str:
        return getattr(self.tipo_inventario, "descripcion", "")

    @property
    def clase_documento_desc(self) -> str:
        return TipoDocumentoConstants.get_clase_documento_display(self.clase_documento)

    def _cuenta_campo(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "cuenta_contable", "") if cuenta else ""

    def _cuenta_desc(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "descripcion", "") if cuenta else ""

    @property
    def cuenta_contable_proceso_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_proceso")

    @property
    def cuenta_contable_proceso_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_proceso")

    @property
    def cuenta_contable_devoluciones_descuentos_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_devoluciones_descuentos")

    @property
    def cuenta_contable_devoluciones_descuentos_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_devoluciones_descuentos")

    @property
    def cuenta_contable_descuentos_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_descuentos")

    @property
    def cuenta_contable_descuentos_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_descuentos")

    @property
    def cuenta_contable_ibua_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_ibua")

    @property
    def cuenta_contable_ibua_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_ibua")

    @property
    def cuenta_contable_icui_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_icui")

    @property
    def cuenta_contable_icui_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_icui")

    @property
    def cuenta_contable_licor_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_licor")

    @property
    def cuenta_contable_licor_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_licor")

    @property
    def cuenta_contable_cigarrillo_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_contable_cigarrillo")

    @property
    def cuenta_contable_cigarrillo_desc(self) -> str:
        return self._cuenta_desc("cuenta_contable_cigarrillo")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="tipo_inventario_desc",
                titulo="Tipo de inventario",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="clase_documento_desc",
                titulo="Clase documento",
                ancho_porcentaje=16,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_proceso_cuenta",
                titulo="Cuenta proceso",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_proceso_desc",
                titulo="Descripción cuenta proceso",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_devoluciones_descuentos_cuenta",
                titulo="Cuenta devoluciones",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_devoluciones_descuentos_desc",
                titulo="Descripción devoluciones",
                ancho_porcentaje=16,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_descuentos_cuenta",
                titulo="Cuenta descuentos",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_descuentos_desc",
                titulo="Descripción descuentos",
                ancho_porcentaje=16,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_ibua_cuenta",
                titulo="Cuenta IBUA",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_icui_cuenta",
                titulo="Cuenta ICUI",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_icui_desc",
                titulo="Descripción cuenta ICUI",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_licor_cuenta",
                titulo="Cuenta licor",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_cigarrillo_cuenta",
                titulo="Cuenta cigarrillo",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=12,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_inventario_descripcion",
                titulo="Tipo de inventario",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="clase_documento",
                titulo="Clase documento",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_proceso_cuenta",
                titulo="Cuenta contable proceso",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_devoluciones_descuentos_cuenta",
                titulo="Cuenta contable devoluciones",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_descuentos_cuenta",
                titulo="Cuenta contable descuentos",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_ibua_cuenta",
                titulo="Cuenta contable IBUA",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_icui_cuenta",
                titulo="Cuenta contable ICUI",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_licor_cuenta",
                titulo="Cuenta contable licor",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_cigarrillo_cuenta",
                titulo="Cuenta contable cigarrillo",
                tipo=str,
            ),
        ]


@auditlog.register()
class TipoInventarioTarifaIvaCuentaContable(models.Model):
    """
    Cuenta PUC por tarifa IVA para un tipo inventario / clase documento.
    """

    tipo_inventario_cuenta = models.ForeignKey(
        TipoInventarioCuentaContable,
        on_delete=models.CASCADE,
        related_name="tarifas_iva",
        verbose_name=_("tipo inventario cuenta contable"),
        db_column="tipo_inventario_cuenta_id",
    )
    tarifa_iva = models.ForeignKey(
        "inventory.DianTarifaIva",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_cuenta",
        verbose_name=_("tarifa IVA"),
    )
    cuenta_contable_iva = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_tarifa_iva",
        verbose_name=_("cuenta contable IVA"),
    )
    cuenta_contable_proceso = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_tarifa_iva_proceso",
        verbose_name=_("cuenta contable proceso"),
    )
    cuenta_contable_inventario = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_tarifa_iva_inventario",
        verbose_name=_("cuenta contable inventario"),
    )
    cuenta_contable_costo = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_tarifa_iva_costo",
        verbose_name=_("cuenta contable costo"),
    )
    cuenta_contable_devoluciones = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_tarifa_iva_devoluciones",
        verbose_name=_("cuenta contable devoluciones"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "inp_tipo_inventario_tarifa_iva_cuenta_contable"
        verbose_name = _("tipo inventario tarifa IVA cuenta contable")
        verbose_name_plural = _("tipos inventario tarifas IVA cuentas contables")
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_inventario_cuenta", "tarifa_iva"],
                name="uq_inp_ti_tarifa_iva_cuenta",
            ),
        ]

    @property
    def tarifa_iva_desc(self) -> str:
        return getattr(self.tarifa_iva, "descripcion", "")

    @property
    def cuenta_contable_iva_cuenta(self) -> str:
        return getattr(self.cuenta_contable_iva, "cuenta_contable", "")

    @property
    def cuenta_contable_iva_desc(self) -> str:
        return getattr(self.cuenta_contable_iva, "descripcion", "")

    @property
    def cuenta_contable_proceso_cuenta(self) -> str:
        return getattr(self.cuenta_contable_proceso, "cuenta_contable", "")

    @property
    def cuenta_contable_proceso_desc(self) -> str:
        return getattr(self.cuenta_contable_proceso, "descripcion", "")

    @property
    def cuenta_contable_inventario_cuenta(self) -> str:
        return getattr(self.cuenta_contable_inventario, "cuenta_contable", "")

    @property
    def cuenta_contable_inventario_desc(self) -> str:
        return getattr(self.cuenta_contable_inventario, "descripcion", "")

    @property
    def cuenta_contable_costo_cuenta(self) -> str:
        return getattr(self.cuenta_contable_costo, "cuenta_contable", "")

    @property
    def cuenta_contable_costo_desc(self) -> str:
        return getattr(self.cuenta_contable_costo, "descripcion", "")

    @property
    def cuenta_contable_devoluciones_cuenta(self) -> str:
        return getattr(self.cuenta_contable_devoluciones, "cuenta_contable", "")

    @property
    def cuenta_contable_devoluciones_desc(self) -> str:
        return getattr(self.cuenta_contable_devoluciones, "descripcion", "")


@auditlog.register()
class TipoInventarioTarifaIncCuentaContable(models.Model):
    """
    Cuenta PUC por tarifa INC para un tipo inventario / clase documento.
    """

    tipo_inventario_cuenta = models.ForeignKey(
        TipoInventarioCuentaContable,
        on_delete=models.CASCADE,
        related_name="tarifas_inc",
        verbose_name=_("tipo inventario cuenta contable"),
        db_column="tipo_inventario_cuenta_id",
    )
    tarifa_inc = models.ForeignKey(
        "inventory.DianTarifaInc",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_cuenta",
        verbose_name=_("tarifa INC"),
    )
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="tipos_inventario_tarifa_inc",
        verbose_name=_("cuenta contable"),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "inp_tipo_inventario_tarifa_inc_cuenta_contable"
        verbose_name = _("tipo inventario tarifa INC cuenta contable")
        verbose_name_plural = _("tipos inventario tarifas INC cuentas contables")
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_inventario_cuenta", "tarifa_inc"],
                name="uq_inp_ti_tarifa_inc_cuenta",
            ),
        ]

    @property
    def tarifa_inc_desc(self) -> str:
        return getattr(self.tarifa_inc, "descripcion", "")

    @property
    def cuenta_contable_cuenta(self) -> str:
        return getattr(self.cuenta_contable, "cuenta_contable", "")

    @property
    def cuenta_contable_desc(self) -> str:
        return getattr(self.cuenta_contable, "descripcion", "")
