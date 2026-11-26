"""Tablas temporales — proceso generación información exógena DIAN."""

from __future__ import annotations

import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _


class TmpDianExogenaNitsCuenta(models.Model):
    """
    Registro intermedio por concepto, NIT y cuenta (formato 1001 y similares).

    Tabla: ``tmp_dian_exogena_nits_cuentas``. Se purga por ``ejecucion_uuid``.
    """

    ejecucion_uuid = models.UUIDField(_("ejecución"), db_index=True, default=uuid.uuid4)
    concepto_dian = models.PositiveIntegerField(_("concepto DIAN"), db_index=True)
    nit = models.CharField(_("NIT"), max_length=20, db_index=True)
    cuenta = models.CharField(_("cuenta contable"), max_length=30)
    columna_destino = models.CharField(
        _("columna destino"),
        max_length=2,
        blank=True,
        default="",
    )
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    valor_base = models.DecimalField(
        _("valor base"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    valor_devolucion = models.DecimalField(
        _("valor devolución"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    bandera = models.PositiveSmallIntegerField(_("bandera cuantía"), default=0)

    class Meta:
        app_label = "contabilidad"
        db_table = "tmp_dian_exogena_nits_cuentas"
        verbose_name = _("temporal exógena NIT cuenta")
        verbose_name_plural = _("temporales exógena NIT cuenta")
        constraints = [
            models.UniqueConstraint(
                fields=["ejecucion_uuid", "concepto_dian", "nit", "cuenta"],
                name="uq_tmp_dex_nits_ej_cta",
            ),
        ]
        indexes = [
            models.Index(
                fields=["ejecucion_uuid", "concepto_dian"],
                name="idx_tmp_dex_nits_ej_con",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.concepto_dian}-{self.nit}-{self.cuenta}"


class TmpDianExogenaNits(models.Model):
    """
    Registro intermedio por concepto y NIT (formatos 1003–1012, 2275, etc.).

    Tabla: ``tmp_dian_exogena_nits``. Se purga por ``ejecucion_uuid``.
    """

    ejecucion_uuid = models.UUIDField(_("ejecución"), db_index=True, default=uuid.uuid4)
    concepto_dian = models.PositiveIntegerField(_("concepto DIAN"), db_index=True)
    nit = models.CharField(_("NIT"), max_length=20, db_index=True)
    columna_destino = models.CharField(
        _("columna destino"),
        max_length=2,
        blank=True,
        default="",
    )
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    valor_base = models.DecimalField(
        _("valor base"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    valor_devolucion = models.DecimalField(
        _("valor devolución"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    bandera = models.PositiveSmallIntegerField(_("bandera cuantía"), default=0)

    class Meta:
        app_label = "contabilidad"
        db_table = "tmp_dian_exogena_nits"
        verbose_name = _("temporal exógena NIT")
        verbose_name_plural = _("temporales exógena NIT")
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "ejecucion_uuid",
                    "concepto_dian",
                    "nit",
                    "columna_destino",
                ],
                name="uq_tmp_dex_nits_only_ej",
            ),
        ]
        indexes = [
            models.Index(
                fields=["ejecucion_uuid", "concepto_dian"],
                name="idx_tmp_dex_nits_only_ej",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.concepto_dian}-{self.nit}"


class TmpDianExogenaFormato1647(models.Model):
    """
    Registro intermedio formato 1647 (anticipos y reintegros).

    Tabla: ``tmp_dian_exogena_formato_1647``. Se purga por ``ejecucion_uuid``.
    """

    ejecucion_uuid = models.UUIDField(_("ejecución"), db_index=True, default=uuid.uuid4)
    concepto_dian = models.PositiveIntegerField(_("concepto DIAN"), db_index=True)
    tercero_origen_nit = models.CharField(_("NIT origen"), max_length=20)
    tercero_origen_dv = models.CharField(
        _("DV origen"), max_length=1, blank=True, default=""
    )
    tercero_origen_tipo_ident = models.CharField(
        _("tipo ident. origen"), max_length=5, blank=True, default=""
    )
    tercero_origen_apellido1 = models.CharField(max_length=30, blank=True, default="")
    tercero_origen_apellido2 = models.CharField(max_length=30, blank=True, default="")
    tercero_origen_nombre1 = models.CharField(max_length=30, blank=True, default="")
    tercero_origen_nombre2 = models.CharField(max_length=30, blank=True, default="")
    tercero_origen_razon_social = models.CharField(
        max_length=250, blank=True, default=""
    )
    tercero_origen_pais = models.CharField(max_length=3, blank=True, default="")
    valor_operacion = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    valor_reintegro = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    valor_retencion = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    tercero_destino_nit = models.CharField(_("NIT destino"), max_length=20)
    tercero_destino_tipo_ident = models.CharField(max_length=5, blank=True, default="")
    tercero_destino_apellido1 = models.CharField(max_length=30, blank=True, default="")
    tercero_destino_apellido2 = models.CharField(max_length=30, blank=True, default="")
    tercero_destino_nombre1 = models.CharField(max_length=30, blank=True, default="")
    tercero_destino_nombre2 = models.CharField(max_length=30, blank=True, default="")
    tercero_destino_razon_social = models.CharField(
        max_length=250, blank=True, default=""
    )
    tercero_destino_direccion = models.CharField(max_length=200, blank=True, default="")
    tercero_destino_departamento = models.CharField(
        max_length=2, blank=True, default=""
    )
    tercero_destino_municipio = models.CharField(max_length=3, blank=True, default="")
    tercero_destino_pais = models.CharField(max_length=3, blank=True, default="")

    class Meta:
        app_label = "contabilidad"
        db_table = "tmp_dian_exogena_formato_1647"
        verbose_name = _("temporal exógena formato 1647")
        verbose_name_plural = _("temporales exógena formato 1647")
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "ejecucion_uuid",
                    "concepto_dian",
                    "tercero_origen_nit",
                    "tercero_destino_nit",
                ],
                name="uq_tmp_dex_fmt1647_ej",
            ),
        ]
        indexes = [
            models.Index(
                fields=["ejecucion_uuid", "concepto_dian"],
                name="idx_tmp_dex_fmt1647_ej",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.concepto_dian}-{self.tercero_origen_nit}-{self.tercero_destino_nit}"
        )
