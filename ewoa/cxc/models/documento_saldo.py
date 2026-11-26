"""Extensión CxC del documento de inventario y saldos por periodo."""

from decimal import Decimal
from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.forma_pago import FormaDePago


@auditlog.register()
class DocumentoCxc(CreateUpdateMixin):
    """
    Un registro por documento de inventario en CxC (`documento_id` único).
    """

    documento = models.OneToOneField(
        Documento,
        on_delete=models.RESTRICT,
        related_name="cxc_documento",
        verbose_name=_("documento"),
    )
    forma_de_pago = models.ForeignKey(
        FormaDePago,
        on_delete=models.RESTRICT,
        related_name="cxc_documentos",
        verbose_name=_("forma de pago"),
    )
    fecha_vencimiento = models.DateField(_("fecha vencimiento"))
    valor_factura = models.DecimalField(
        _("valor factura"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_notas_debito = models.DecimalField(
        _("valor notas débito"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_notas_credito = models.DecimalField(
        _("valor notas crédito"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    saldo = models.DecimalField(
        _("saldo"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("documento CxC")
        verbose_name_plural = _("documentos CxC")
        db_table = "inm_documento_cxc"

    def __str__(self) -> str:
        return f"CxC {self.documento_id} — {self.saldo}"

    def __repr__(self) -> str:
        return f"DocumentoCxc(id={self.pk}, documento_id={self.documento_id})"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="documento.tipo_de_documento.codigo",
                titulo="Tipo documento",
            ),
            ExportarColumnaProp(llave="documento.prefijo", titulo="Prefijo"),
            ExportarColumnaProp(
                llave="documento.numero_documento", titulo="Número documento"
            ),
            ExportarColumnaProp(
                llave="forma_de_pago.descripcion", titulo="Forma de pago"
            ),
            ExportarColumnaProp(
                llave="fecha_vencimiento", titulo="Fecha vencimiento", es_fecha=True
            ),
            ExportarColumnaProp(llave="valor_factura", titulo="Valor factura"),
            ExportarColumnaProp(llave="valor_notas_debito", titulo="Valor N/D"),
            ExportarColumnaProp(llave="valor_notas_credito", titulo="Valor N/C"),
            ExportarColumnaProp(llave="saldo", titulo="Saldo"),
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
                llave="tipo_documento_codigo", titulo="Código tipo documento", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="prefijo", titulo="Prefijo", tipo=str),
            CampoDescripcionTipoImportar(
                llave="numero_documento", titulo="Número documento", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="forma_de_pago_descripcion", titulo="Forma de pago", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_vencimiento", titulo="Fecha vencimiento", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_factura", titulo="Valor factura", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_notas_debito", titulo="Valor notas débito", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_notas_credito", titulo="Valor notas crédito", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="saldo", titulo="Saldo", tipo=str),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class SaldoCxc(CreateUpdateMixin):
    """
    Saldo agregado por año, mes y documento.
    Mes calendario (1..12).
    """

    anio = models.PositiveSmallIntegerField(
        _("año"),
        validators=[MinValueValidator(2000), MaxValueValidator(2999)],
    )
    mes = models.PositiveSmallIntegerField(
        _("mes"),
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    documento = models.ForeignKey(
        Documento,
        on_delete=models.RESTRICT,
        related_name="cxc_saldos",
        verbose_name=_("documento"),
        db_index=True,
    )
    saldo = models.DecimalField(
        _("saldo"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("saldo CxC")
        verbose_name_plural = _("saldos CxC")
        db_table = "cce_saldo_cxc"
        constraints = [
            models.UniqueConstraint(
                fields=("anio", "mes", "documento"),
                name="cxc_uq_saldo_anio_mes_documento",
            ),
        ]
        indexes = [
            models.Index(fields=["anio", "mes", "documento"]),
        ]

    def __str__(self) -> str:
        return f"{self.anio}-{self.mes:02d} doc={self.documento_id} saldo={self.saldo}"

    def __repr__(self) -> str:
        return (
            f"SaldoCxc(id={self.pk}, anio={self.anio}, mes={self.mes}, "
            f"documento_id={self.documento_id})"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(llave="mes", titulo="Mes"),
            ExportarColumnaProp(
                llave="documento.tipo_de_documento.codigo",
                titulo="Tipo documento",
            ),
            ExportarColumnaProp(llave="documento.prefijo", titulo="Prefijo"),
            ExportarColumnaProp(
                llave="documento.numero_documento", titulo="Número documento"
            ),
            ExportarColumnaProp(llave="saldo", titulo="Saldo"),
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
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(llave="mes", titulo="Mes", tipo=int),
            CampoDescripcionTipoImportar(
                llave="tipo_documento_codigo", titulo="Código tipo documento", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="prefijo", titulo="Prefijo", tipo=str),
            CampoDescripcionTipoImportar(
                llave="numero_documento", titulo="Número documento", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="saldo", titulo="Saldo", tipo=str),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class SaldoAnticipoTercero(CreateUpdateMixin):
    """
    Saldo de anticipos por tercero y periodo.
    """

    anio = models.PositiveSmallIntegerField(
        _("año"),
        validators=[MinValueValidator(2000), MaxValueValidator(2999)],
    )
    mes = models.PositiveSmallIntegerField(
        _("mes"),
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.RESTRICT,
        related_name="cxc_saldos_anticipo",
        verbose_name=_("tercero"),
        db_index=True,
    )
    saldo = models.DecimalField(
        _("saldo"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("saldo anticipo tercero")
        verbose_name_plural = _("saldos anticipo tercero")
        db_table = "cce_saldo_anticipo_tercero"
        constraints = [
            models.UniqueConstraint(
                fields=("anio", "mes", "tercero"),
                name="cxc_uq_saldo_anticipo_anio_mes_tercero",
            ),
        ]
        indexes = [
            models.Index(fields=["anio", "mes", "tercero"]),
        ]

    def __str__(self) -> str:
        return (
            f"{self.anio}-{self.mes:02d} tercero={self.tercero_id} saldo={self.saldo}"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(llave="mes", titulo="Mes"),
            ExportarColumnaProp(llave="tercero.identificacion", titulo="Tercero"),
            ExportarColumnaProp(
                llave="tercero.descripcion", titulo="Tercero descripción"
            ),
            ExportarColumnaProp(llave="saldo", titulo="Saldo"),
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
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(llave="mes", titulo="Mes", tipo=int),
            CampoDescripcionTipoImportar(
                llave="tercero_identificacion", titulo="Tercero", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="saldo", titulo="Saldo", tipo=str),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]
