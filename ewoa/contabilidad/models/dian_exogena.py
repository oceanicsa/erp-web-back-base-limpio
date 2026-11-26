"""Catálogo DIAN información exógena — formatos y conceptos (BD empresa)."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import List

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.utils.exogena_formato_utils import (
    calcular_cuantia_minima_pesos,
    resolve_db_alias,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class DianExogenaFormato(models.Model):
    """
    Formatos de reporte de información exógena DIAN.

    Tabla: ``ctp_dian_exogena_formato``. Maestro replicado desde admin por ``uuid``.
    """

    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    formato = models.PositiveIntegerField(
        _("formato"),
        unique=True,
        db_index=True,
        validators=[MinValueValidator(1)],
    )
    descripcion = models.CharField(_("descripción"), max_length=250)
    version = models.PositiveIntegerField(
        _("versión"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    cuantia_minima_uvts = models.DecimalField(
        _("cuantía mínima UVTs"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    activo = models.BooleanField(_("activo"), default=True)
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_dian_exogena_formato"
        verbose_name = _("formato exógena DIAN")
        verbose_name_plural = _("formatos exógena DIAN")
        ordering = ["formato"]
        indexes = [
            models.Index(fields=["descripcion"], name="idx_ctp_dex_fmt_descripcion"),
        ]
        permissions = [
            (
                "dianexogenaformato_export",
                _("Exportar formatos exógena"),
            ),
            (
                "dianexogenaformato_print",
                _("Imprimir formatos exógena"),
            ),
            (
                "dianexogenaformato_generate",
                _("Generar formatos exógena"),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.formato} — {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def cuantia_minina_pesos(self) -> Decimal:
        return calcular_cuantia_minima_pesos(
            self.cuantia_minima_uvts,
            using=resolve_db_alias(self),
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="formato",
                titulo="Formato",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=28,
            ),
            ExportarColumnaProp(
                llave="version",
                titulo="Versión",
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="cuantia_minima_uvts",
                titulo="Cuantía mínima UVTs",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="cuantia_minina_pesos",
                titulo="Cuantía mínima pesos",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=9,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
                ancho_porcentaje=9,
            ),
        ]


@auditlog.register()
class DianExogenaConcepto(models.Model):
    """
    Conceptos por formato de información exógena DIAN.

    Tabla: ``ctp_dian_exogena_concepto``. Maestro replicado desde admin por ``uuid``.
    """

    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    formato = models.ForeignKey(
        DianExogenaFormato,
        on_delete=models.CASCADE,
        related_name="conceptos",
        verbose_name=_("formato"),
        db_index=True,
    )
    concepto = models.PositiveIntegerField(
        _("concepto"),
        validators=[MinValueValidator(1)],
    )
    descripcion = models.CharField(_("descripción"), max_length=250)
    tercero_presentacion = models.ForeignKey(
        "common.Tercero",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dian_exogena_conceptos_presentacion",
        verbose_name=_("tercero presentación"),
        db_column="tercero_presentacion_id",
    )
    aplica_cuantia_minima = models.BooleanField(
        _("aplica cuantía mínima"),
        default=True,
    )
    activo = models.BooleanField(_("activo"), default=True)
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_dian_exogena_concepto"
        verbose_name = _("concepto exógena DIAN")
        verbose_name_plural = _("conceptos exógena DIAN")
        ordering = ["formato_id", "concepto"]
        constraints = [
            models.UniqueConstraint(
                fields=["formato", "concepto"],
                name="uq_ctp_dian_exogena_concepto_formato_concepto",
            ),
        ]
        indexes = [
            models.Index(fields=["descripcion"], name="idx_ctp_dex_con_descripcion"),
        ]
        permissions = [
            (
                "dianexogenaconcepto_export",
                _("Exportar conceptos exógena"),
            ),
            (
                "dianexogenaconcepto_print",
                _("Imprimir conceptos exógena"),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.formato.formato}-{self.concepto} — {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="formato.formato",
                titulo="Formato",
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="formato.descripcion",
                titulo="Descripción formato",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="concepto",
                titulo="Concepto",
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="tercero_presentacion.identificacion",
                titulo="NIT tercero presentación",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="tercero_presentacion.descripcion",
                titulo="Tercero presentación",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="aplica_cuantia_minima",
                titulo="Aplica cuantía mínima",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
                ancho_porcentaje=6,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
                ancho_porcentaje=8,
            ),
        ]


class ModoCalculoValorExogenaChoices(models.TextChoices):
    INTERNO = "I", _("Interno")
    DEBITOS = "D", _("Débitos")
    CREDITOS = "C", _("Créditos")
    DEBITOS_MENOS_CREDITOS = "DC", _("Débitos - Créditos")
    CREDITOS_MENOS_DEBITOS = "CD", _("Créditos - Débitos")


@auditlog.register()
class DianExogenaConceptoCuentaDevolucion(models.Model):
    """
    Cuentas contables de devolución asociadas a un concepto exógena.

    Tabla: ``ctp_dian_exogena_concepto_cuenta_devolucion`` (solo BD empresa).
    """

    concepto = models.ForeignKey(
        DianExogenaConcepto,
        on_delete=models.CASCADE,
        related_name="cuentas_devolucion",
        verbose_name=_("concepto"),
        db_index=True,
    )
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="dian_exogena_conceptos_devolucion",
        verbose_name=_("cuenta contable"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_dian_exogena_concepto_cuenta_devolucion"
        verbose_name = _("concepto exógena cuenta devolución")
        verbose_name_plural = _("conceptos exógena cuentas devolución")
        ordering = ["concepto_id", "cuenta_contable_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["concepto", "cuenta_contable"],
                name="uq_ctp_dex_con_cuenta_dev_concepto_cuenta",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.concepto_id} — devolución — {self.cuenta_contable_id}"


@auditlog.register()
class DianExogenaConceptoComprobanteExcluir(models.Model):
    """
    Tipos de comprobante excluidos del cálculo de un concepto exógena.

    Tabla: ``ctp_dian_exogena_concepto_comprobante_excluir`` (solo BD empresa).
    """

    concepto = models.ForeignKey(
        DianExogenaConcepto,
        on_delete=models.CASCADE,
        related_name="comprobantes_excluir",
        verbose_name=_("concepto"),
        db_index=True,
    )
    tipo_comprobante = models.ForeignKey(
        "contabilidad.TipoComprobante",
        on_delete=models.CASCADE,
        related_name="dian_exogena_conceptos_excluidos",
        verbose_name=_("tipo comprobante"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_dian_exogena_concepto_comprobante_excluir"
        verbose_name = _("concepto exógena comprobante excluir")
        verbose_name_plural = _("conceptos exógena comprobantes excluir")
        ordering = ["concepto_id", "tipo_comprobante_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["concepto", "tipo_comprobante"],
                name="uq_ctp_dex_con_comp_exc_concepto_tipo",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.concepto_id} — excluir — {self.tipo_comprobante_id}"


@auditlog.register()
class DianExogenaCuentaContable(models.Model):
    """
    Cuentas contables y modo de cálculo por concepto exógena.

    Tabla: ``ctp_dian_exogena_cuenta_contable`` (solo BD empresa).
    """

    concepto = models.ForeignKey(
        DianExogenaConcepto,
        on_delete=models.CASCADE,
        related_name="cuentas_contables",
        verbose_name=_("concepto"),
        db_index=True,
    )
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="dian_exogena_cuentas_contables",
        verbose_name=_("cuenta contable"),
    )
    columna_destino = models.CharField(
        _("columna destino"),
        max_length=2,
        null=True,
        blank=True,
    )
    modo_calculo_valor = models.CharField(
        _("modo cálculo valor"),
        max_length=2,
        choices=ModoCalculoValorExogenaChoices.choices,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_dian_exogena_cuenta_contable"
        verbose_name = _("cuenta contable exógena")
        verbose_name_plural = _("cuentas contables exógena")
        ordering = ["concepto_id", "cuenta_contable_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["concepto", "cuenta_contable"],
                name="uq_ctp_dex_cuenta_cont_concepto_cuenta",
            ),
        ]
        permissions = [
            (
                "dianexogenacuentacontable_export",
                _("Exportar cuentas concepto exógena"),
            ),
            (
                "dianexogenacuentacontable_print",
                _("Imprimir cuentas concepto exógena"),
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.concepto_id} — {self.cuenta_contable_id} — "
            f"{self.modo_calculo_valor}"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="concepto.concepto",
                titulo="Concepto",
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="concepto.descripcion",
                titulo="Descripción concepto",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable.cuenta_contable",
                titulo="Cuenta contable",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable.descripcion",
                titulo="Descripción cuenta",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="columna_destino",
                titulo="Columna destino",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="modo_calculo_valor",
                titulo="Modo cálculo",
                ancho_porcentaje=10,
            ),
        ]


@auditlog.register()
class DianExogenaColumnaDestino(models.Model):
    """Columnas destino por formato — réplica del maestro admin."""

    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    formato = models.ForeignKey(
        DianExogenaFormato,
        on_delete=models.CASCADE,
        related_name="columnas_destino",
        verbose_name=_("formato"),
        db_index=True,
    )
    columna = models.CharField(
        _("columna"),
        max_length=2,
    )
    descripcion = models.CharField(
        _("descripción"),
        max_length=250,
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_dian_exogena_columna_destino"
        verbose_name = _("columna destino exógena")
        verbose_name_plural = _("columnas destino exógena")
        ordering = ["formato_id", "columna"]
        constraints = [
            models.UniqueConstraint(
                fields=["formato", "columna"],
                name="uq_ctp_dex_col_dest_formato_columna",
            ),
        ]
        permissions = [
            (
                "dianexogenacolumnadestino_export",
                _("Exportar columnas destino exógena"),
            ),
            (
                "dianexogenacolumnadestino_print",
                _("Imprimir columnas destino exógena"),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.formato.formato}-{self.columna}"

    @property
    def etiqueta(self) -> str:
        return f"{self.columna} — {self.descripcion}"
