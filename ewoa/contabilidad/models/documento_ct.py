"""
Documentos contables (cabecera).
"""

from __future__ import annotations

from decimal import Decimal
from typing import List

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class EstadoEdicionDocumentoCtChoices(models.IntegerChoices):
    EN_EDICION = 0, _("En edición")
    CERRADO = 1, _("Cerrado")


@auditlog.register()
class DocumentoCt(models.Model):
    """Cabecera de comprobante contable.

    Tabla: ctm_documento (BD empresa).
    Índice único: tipo_comprobante + prefijo + numero_documento.
    """

    tipo_comprobante = models.ForeignKey(
        TipoComprobante,
        on_delete=models.RESTRICT,
        related_name="documentos_ct",
        verbose_name=_("tipo de comprobante"),
        db_index=True,
    )
    prefijo = models.CharField(
        _("prefijo"),
        max_length=5,
    )
    numero_documento = models.PositiveIntegerField(
        _("número de documento"),
    )
    anio = models.PositiveIntegerField(
        _("año"),
        validators=[MinValueValidator(2000), MaxValueValidator(2999)],
    )
    mes = models.PositiveSmallIntegerField(
        _("mes"),
        validators=[MinValueValidator(1), MaxValueValidator(13)],
    )
    dia = models.PositiveSmallIntegerField(
        _("día"),
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    fecha_texto = models.CharField(
        _("fecha (texto)"),
        max_length=10,
        help_text=_("Formato YYYY-MM-DD derivado de año, mes y día."),
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="documentos_ct",
        verbose_name=_("tercero"),
    )
    documento_externo = models.CharField(
        _("documento externo"),
        max_length=50,
        blank=True,
        default="",
    )
    anulado = models.BooleanField(
        _("anulado"),
        default=False,
    )
    estado_edicion = models.IntegerField(
        _("estado de edición"),
        choices=EstadoEdicionDocumentoCtChoices.choices,
        default=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    total_debitos = models.DecimalField(
        _("total débitos"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_creditos = models.DecimalField(
        _("total créditos"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )
    observaciones = models.TextField(
        _("observaciones"),
        blank=True,
        default="",
    )
    asiento_ajustado_manual = models.BooleanField(
        _("asiento ajustado manualmente"),
        default=False,
        db_index=True,
    )
    asiento_ajustado_en = models.DateTimeField(
        _("asiento ajustado en"),
        null=True,
        blank=True,
    )
    asiento_ajustado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_ct_ajuste_asiento",
        verbose_name=_("asiento ajustado por"),
    )
    documento_inv_origen = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_ct_origen",
        verbose_name=_("documento inventario origen"),
    )
    recibo_origen = models.ForeignKey(
        "cxc.ReciboCaja",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_ct_origen",
        verbose_name=_("recibo caja origen"),
    )
    comp_egreso_origen = models.ForeignKey(
        "cxp.EgresoPago",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_ct_origen",
        verbose_name=_("comprobante egreso origen"),
    )
    pos_recibo_ingreso_origen = models.ForeignKey(
        "pos.PosReciboIngreso",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_ct_origen",
        verbose_name=_("recibo ingreso POS origen"),
    )
    pos_recibo_egreso_origen = models.ForeignKey(
        "pos.PosReciboEgreso",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_ct_origen",
        verbose_name=_("recibo egreso POS origen"),
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        related_name="documentos_ct_creados",
        verbose_name=_("usuario"),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctm_documento"
        verbose_name = _("documento contable")
        verbose_name_plural = _("documentos contables")
        ordering = ["prefijo", "numero_documento"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_comprobante", "prefijo", "numero_documento"],
                name="uq_ctm_documento_tipo_prefijo_numero",
            ),
        ]
        indexes = [
            models.Index(
                fields=["anio", "mes"],
                name="idx_ctm_documento_anio_mes",
            ),
            models.Index(
                fields=["tipo_comprobante", "prefijo", "numero_documento"],
                name="idx_ctm_doc_tipo_pref_num",
            ),
        ]
        permissions = [
            (
                "certificado_retefuente_generate",
                _("Generar certificado de retención en la fuente"),
            ),
            (
                "certificado_reteica_generate",
                _("Generar certificado de ReteICA"),
            ),
        ]

    def __str__(self) -> str:
        tipo_cod = getattr(self.tipo_comprobante, "codigo", self.tipo_comprobante_id)
        return f"{tipo_cod} {self.prefijo}-{self.numero_documento}"

    @property
    def estado_edicion_desc(self) -> str:
        return self.get_estado_edicion_display()

    def en_estado_edicion(self) -> bool:
        return self.estado_edicion == EstadoEdicionDocumentoCtChoices.EN_EDICION

    def esta_cerrado(self) -> bool:
        return self.estado_edicion == EstadoEdicionDocumentoCtChoices.CERRADO

    def esta_anulado(self) -> bool:
        return self.anulado

    def esta_descuadrado(self) -> bool:
        if self.anulado:
            return False
        if self.total_debitos == Decimal("0") and self.total_creditos == Decimal("0"):
            return False
        return self.total_debitos != self.total_creditos

    @staticmethod
    def construir_fecha_texto(anio: int, mes: int, dia: int) -> str:
        return f"{anio:04d}-{mes:02d}-{dia:02d}"

    def actualizar_fecha_texto(self) -> None:
        self.fecha_texto = self.construir_fecha_texto(self.anio, self.mes, self.dia)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="tipo_comprobante.codigo",
                titulo="Tipo comprobante",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(llave="prefijo", titulo="Prefijo", ancho_porcentaje=8),
            ExportarColumnaProp(
                llave="numero_documento",
                titulo="Número documento",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="fecha_texto",
                titulo="Fecha",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="tercero.descripcion",
                titulo="Tercero",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="estado_edicion_desc", titulo="Estado edición", ancho_porcentaje=8
            ),
            ExportarColumnaProp(llave="anulado", titulo="Anulado", ancho_porcentaje=6),
            ExportarColumnaProp(
                llave="total_debitos",
                titulo="Total débitos",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="total_creditos",
                titulo="Total créditos",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="observaciones",
                titulo="Observaciones",
                ancho_porcentaje=20,
            ),
        ]
