"""Recibo de caja y movimientos por cuenta bancaria (CxC)."""

from decimal import Decimal
from typing import List

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.bodega import Bodega

# Especificación: valor_recibido > 0 (mínimo positivo con 6 decimales).
_MIN_VALOR_RECIBIDO = Decimal("0.000001")


class TipoDocumentoReciboChoices(models.TextChoices):
    RECIBO = "recibo", _("recibo")
    NOTA_CREDITO = "nota_credito", _("nota crédito")
    NOTA_DEBITO = "nota_debito", _("nota débito")


class EstadoInterfazContabilidadChoices(models.IntegerChoices):
    """Mismos valores que inventario (HU-CTB-002)."""

    SIN_INTERFAZAR = 0, _("Sin interfazar")
    INTERFAZADO = 1, _("Interfazado")
    PENDIENTE_CONTABILIDAD = 2, _("Pendiente contabilidad")
    EN_PROCESO = 5, _("En proceso interfaz")


@auditlog.register()
class ReciboCaja(CreateUpdateMixin):
    """Recibo de caja; único por bodega + tipo + número."""

    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        related_name="cxc_recibos_caja",
        verbose_name=_("bodega"),
    )
    tipo_documento_recibo = models.CharField(
        _("tipo documento recibo"),
        max_length=20,
        choices=TipoDocumentoReciboChoices.choices,
    )
    numero_recibo = models.PositiveIntegerField(_("número recibo"))
    fecha = models.DateField(_("fecha"))
    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.RESTRICT,
        related_name="cxc_recibos_caja",
        verbose_name=_("tercero"),
    )
    descripcion = models.CharField(
        _("descripción"), max_length=255, blank=True, default=""
    )
    anulado = models.BooleanField(_("anulado"), default=False)
    valor_excedente = models.DecimalField(
        _("valor excedente"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_anticipo_aplicado = models.DecimalField(
        _("valor anticipo aplicado"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    saldo_cartera = models.DecimalField(
        _("saldo cartera"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )
    ajuste_al_peso = models.DecimalField(
        _("ajuste al peso"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="cxc_recibos_caja",
        verbose_name=_("usuario"),
    )
    estado_interfaz_contabilidad = models.PositiveSmallIntegerField(
        _("estado interfaz contabilidad"),
        choices=EstadoInterfazContabilidadChoices.choices,
        default=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("recibo de caja")
        verbose_name_plural = _("recibos de caja")
        db_table = "ccm_recibo_caja"
        constraints = [
            models.UniqueConstraint(
                fields=("bodega", "tipo_documento_recibo", "numero_recibo"),
                name="cxc_uq_recibo_bodega_tipo_numero",
            ),
        ]
        ordering = ["-fecha", "bodega", "tipo_documento_recibo", "numero_recibo"]

    def __str__(self) -> str:
        return (
            f"Recibo {self.bodega.prefijo if self.bodega else ''}-"
            f"{self.tipo_documento_recibo}-{self.numero_recibo} ({self.fecha})"
        )

    def __repr__(self) -> str:
        return (
            "ReciboCaja("
            f"id={self.pk}, bodega_id={self.bodega_id}, "
            f"tipo_documento_recibo={self.tipo_documento_recibo}, numero_recibo={self.numero_recibo}"
            ")"
        )

    @property
    def numero(self):
        """Compatibilidad temporal con código legado."""
        return self.numero_recibo

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="bodega.descripcion", titulo="Bodega"),
            ExportarColumnaProp(
                llave="tipo_documento_recibo",
                titulo="Tipo documento recibo",
            ),
            ExportarColumnaProp(llave="numero_recibo", titulo="Número recibo"),
            ExportarColumnaProp(llave="fecha", titulo="Fecha", es_fecha=True),
            ExportarColumnaProp(llave="tercero.identificacion", titulo="Tercero"),
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="anulado", titulo="Anulado"),
            ExportarColumnaProp(llave="valor_excedente", titulo="Valor excedente"),
            ExportarColumnaProp(
                llave="valor_anticipo_aplicado", titulo="Valor anticipo aplicado"
            ),
            ExportarColumnaProp(llave="saldo_cartera", titulo="Saldo cartera"),
            ExportarColumnaProp(llave="ajuste_al_peso", titulo="Ajuste al peso"),
            ExportarColumnaProp(llave="usuario.username", titulo="Usuario"),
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
                llave="tipo_documento_recibo", titulo="Tipo documento recibo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="numero_recibo", titulo="Número recibo", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="fecha", titulo="Fecha", tipo=str),
            CampoDescripcionTipoImportar(
                llave="tercero_identificacion", titulo="Tercero", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="anulado", titulo="Anulado", tipo=bool),
            CampoDescripcionTipoImportar(
                llave="valor_excedente", titulo="Valor excedente", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_anticipo_aplicado",
                titulo="Valor anticipo aplicado",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="saldo_cartera", titulo="Saldo cartera", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="ajuste_al_peso", titulo="Ajuste al peso", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="usuario_username", titulo="Usuario", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class ReciboCuentaBancaria(CreateUpdateMixin):
    """Línea de cobro del recibo: forma de pago (tesorería) y banco opcional (dispersión)."""

    recibo_caja = models.ForeignKey(
        ReciboCaja,
        on_delete=models.CASCADE,
        related_name="cuentas_bancarias",
        verbose_name=_("recibo de caja"),
        db_index=True,
    )
    forma_pago = models.ForeignKey(
        "inventory.FormaDePago",
        on_delete=models.RESTRICT,
        related_name="cxc_recibos_detalle",
        verbose_name=_("forma de pago"),
        null=True,
        blank=True,
    )
    cuenta_bancaria_caja = models.ForeignKey(
        "cxc.CuentaBancariaCaja",
        on_delete=models.RESTRICT,
        related_name="recibos_detalle",
        verbose_name=_("cuenta bancaria / caja"),
        null=True,
        blank=True,
    )
    valor_recibido = models.DecimalField(
        _("valor recibido"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(_MIN_VALOR_RECIBIDO)],
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("recibo cuenta bancaria")
        verbose_name_plural = _("recibos cuenta bancaria")
        db_table = "ccm_recibo_cuenta_bancaria"
        ordering = ["recibo_caja", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=("recibo_caja", "cuenta_bancaria_caja"),
                condition=models.Q(cuenta_bancaria_caja__isnull=False),
                name="cxc_uq_recibo_cuenta_bancaria",
            ),
            models.UniqueConstraint(
                fields=("recibo_caja", "forma_pago"),
                condition=models.Q(forma_pago__isnull=False),
                name="cxc_uq_recibo_forma_pago",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.recibo_caja_id} — {self.valor_recibido}"

    def __repr__(self) -> str:
        return (
            f"ReciboCuentaBancaria(id={self.pk}, recibo_caja_id={self.recibo_caja_id}, "
            f"forma_pago_id={self.forma_pago_id}, "
            f"cuenta_bancaria_caja_id={self.cuenta_bancaria_caja_id})"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="recibo_caja.bodega.descripcion", titulo="Bodega recibo"
            ),
            ExportarColumnaProp(
                llave="recibo_caja.numero_recibo", titulo="Número recibo"
            ),
            ExportarColumnaProp(
                llave="cuenta_bancaria_caja.numero_cuenta", titulo="Número cuenta"
            ),
            ExportarColumnaProp(
                llave="cuenta_bancaria_caja.banco_caja.descripcion",
                titulo="Banco / caja",
            ),
            ExportarColumnaProp(llave="valor_recibido", titulo="Valor recibido"),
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
                llave="recibo_caja_id", titulo="Id recibo de caja", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_bancaria_caja_id",
                titulo="Id cuenta bancaria / caja",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="valor_recibido", titulo="Valor recibido", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class ReciboFacturaPagada(CreateUpdateMixin):
    """Detalle de facturas pagadas por cada recibo (`ccm_recibo_factura_pagada`).

    `documento` referencia `inm_documento`.
    Un mismo documento puede aparecer en varios recibos (abonos parciales en el tiempo),
    pero no debe repetirse dentro del mismo recibo.
    """

    recibo_caja = models.ForeignKey(
        ReciboCaja,
        on_delete=models.CASCADE,
        related_name="facturas_pagadas",
        verbose_name=_("recibo de caja"),
        db_index=True,
    )
    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.RESTRICT,
        related_name="recibos_factura_pagada",
        verbose_name=_("documento"),
    )
    valor_pagado = models.DecimalField(
        _("valor pagado"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(_MIN_VALOR_RECIBIDO)],
    )
    valor_descuento = models.DecimalField(
        _("valor descuento"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_retefuente = models.DecimalField(
        _("valor retefuente"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_reteica = models.DecimalField(
        _("valor reteica"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    ajuste_al_peso = models.DecimalField(
        _("ajuste al peso"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("recibo factura pagada")
        verbose_name_plural = _("recibos facturas pagadas")
        db_table = "ccm_recibo_factura_pagada"
        ordering = ["recibo_caja", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=("recibo_caja", "documento"),
                name="cxc_uq_recibo_documento",
            ),
        ]

    def __str__(self) -> str:
        return f"Recibo {self.recibo_caja_id} — Doc {self.documento_id} — {self.valor_pagado}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="recibo_caja.bodega.descripcion", titulo="Bodega recibo"
            ),
            ExportarColumnaProp(
                llave="recibo_caja.numero_recibo", titulo="Número recibo"
            ),
            ExportarColumnaProp(llave="documento.prefijo", titulo="Prefijo documento"),
            ExportarColumnaProp(
                llave="documento.numero_documento", titulo="Número documento"
            ),
            ExportarColumnaProp(llave="valor_pagado", titulo="Valor pagado"),
            ExportarColumnaProp(llave="valor_descuento", titulo="Valor descuento"),
            ExportarColumnaProp(llave="valor_retefuente", titulo="Valor retefuente"),
            ExportarColumnaProp(llave="valor_reteica", titulo="Valor reteica"),
            ExportarColumnaProp(llave="ajuste_al_peso", titulo="Ajuste al peso"),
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
                llave="recibo_caja_id", titulo="Id recibo de caja", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="documento_id", titulo="Id documento", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="valor_pagado", titulo="Valor pagado", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_descuento", titulo="Valor descuento", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_retefuente", titulo="Valor retefuente", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_reteica", titulo="Valor reteica", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="ajuste_al_peso", titulo="Ajuste al peso", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]
