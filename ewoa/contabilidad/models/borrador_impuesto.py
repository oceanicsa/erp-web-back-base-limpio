"""
Modelos — borrador de impuestos (HU-BI-001).

Fase 1 — parametrización:
    - ``ctp_borrador_impuesto_casilla``: catálogo de casillas (seed migración).
    - ``ctp_borrador_impuesto_parametrizacion``: fórmulas PUC por casilla.

Fase 2 — previsualización por período:
    - ``ctp_borrador_impuesto_declaracion``: cabecera por tipo + año/mes.
    - ``ctp_borrador_impuesto_declaracion_valor``: valor calculado/manual por casilla.
    - ``ctp_borrador_impuesto_ica_actividad``: filas dinámicas ICA por declaración.

Fase 3 (descartada): envío RPA formularios 300/350.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    EstadoBorradorImpuestoDeclaracionChoices,
    TipoImpuestoBorradorChoices,
)


@auditlog.register()
class BorradorImpuestoCasilla(models.Model):
    """
    Catálogo de casillas/renglones por formulario DIAN.

    Cada registro representa un renglón del formulario 300, 350 o ICA.
    El catálogo es común a todos los tenants y se inserta vía migración
    ``0031_borrador_impuesto_fase1`` (``borrador_impuesto_casilla_seed``).

    Attributes:
        tipo_impuesto: IVA (1), Retención (2) o ICA (3).
        numero_casilla: Número oficial del renglón en el formulario DIAN.
        concepto: Descripción legible del renglón.
        seccion: Agrupación visual (p. ej. «Ingresos», «Importaciones»).
        orden: Orden de presentación en pantalla.
        es_parametrizable: Si ``False``, la DIAN calcula el valor (no admite fórmula).
        grupo_concepto: Agrupa pares base/retención en el formulario 350.
        tipo_par: ``base`` | ``retencion`` en pares del 350; vacío en otros casos.
    """

    tipo_impuesto = models.PositiveSmallIntegerField(
        _("tipo de impuesto"),
        choices=TipoImpuestoBorradorChoices.choices,
        db_index=True,
    )
    numero_casilla = models.CharField(
        _("número de casilla"),
        max_length=10,
        db_index=True,
    )
    concepto = models.CharField(_("concepto"), max_length=250)
    seccion = models.CharField(_("sección"), max_length=120, blank=True, default="")
    orden = models.PositiveIntegerField(_("orden"), default=0, db_index=True)
    es_parametrizable = models.BooleanField(
        _("es parametrizable"),
        default=True,
        help_text=_("False para totales calculados por la DIAN."),
    )
    grupo_concepto = models.CharField(
        _("grupo concepto"),
        max_length=120,
        blank=True,
        default="",
        help_text=_("Agrupa pares base/retención en el formulario 350."),
    )
    tipo_par = models.CharField(
        _("tipo par"),
        max_length=12,
        blank=True,
        default="",
        help_text=_("base | retencion en formulario 350."),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_borrador_impuesto_casilla"
        verbose_name = _("casilla borrador impuesto")
        verbose_name_plural = _("casillas borrador impuesto")
        ordering = ["tipo_impuesto", "orden", "numero_casilla"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_impuesto", "numero_casilla"],
                name="uq_ctp_borrador_imp_casilla_tipo_num",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_tipo_impuesto_display()} — {self.numero_casilla}"


@auditlog.register()
class BorradorImpuestoParametrizacion(models.Model):
    """
    Fórmula de cálculo por casilla (por empresa / BD tenant).

    Relación OneToOne con :class:`BorradorImpuestoCasilla`. Solo existe registro
    cuando el usuario guardó al menos una vez la parametrización de esa casilla.

    La fórmula referencia cuentas del PUC con operadores aritméticos. Se valida
    en :func:`ewoa.contabilidad.services.borrador_impuesto_formula_validator.validar_formula_parametrizacion`.

    Attributes:
        casilla: Casilla parametrizada.
        formula: Expresión PUC (``4135+240810``). Cadena vacía = valor manual en preview.
        created_at / updated_at: Auditoría de cambios.
    """

    casilla = models.OneToOneField(
        BorradorImpuestoCasilla,
        on_delete=models.CASCADE,
        related_name="parametrizacion",
        verbose_name=_("casilla"),
    )
    formula = models.TextField(
        _("fórmula"),
        blank=True,
        default="",
        help_text=_(
            "Expresión con cuentas PUC y operadores +, −, ×, /. Vacío = manual."
        ),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_borrador_impuesto_parametrizacion"
        verbose_name = _("parametrización borrador impuesto")
        verbose_name_plural = _("parametrizaciones borrador impuesto")
        permissions = [
            (
                "borradorimpuestoparametrizacion_configure",
                _("Configurar borrador de impuestos"),
            ),
        ]

    def __str__(self) -> str:
        return f"Param {self.casilla_id}"


@auditlog.register()
class BorradorImpuestoDeclaracion(models.Model):
    """
    Borrador o declaración definitiva de un formulario para un período.

    Una empresa solo puede tener un registro por ``(tipo_impuesto, anio, mes)``.
    El cálculo materializa valores en :class:`BorradorImpuestoDeclaracionValor`.

    Attributes:
        tipo_impuesto: IVA, Retención o ICA.
        anio / mes: Período contable (mes 1–12; no se usa mes 13).
        estado: ``borrador`` (editable) o ``definitivo`` (bloqueado).
        calculado_en: Última ejecución del motor de cálculo.
        marcado_definitivo_en / marcado_definitivo_por: Trazabilidad de cierre.
        created_by: Usuario que generó el borrador.
    """

    tipo_impuesto = models.PositiveSmallIntegerField(
        _("tipo de impuesto"),
        choices=TipoImpuestoBorradorChoices.choices,
        db_index=True,
    )
    anio = models.PositiveIntegerField(_("año"), db_index=True)
    mes = models.PositiveSmallIntegerField(_("mes"), db_index=True)
    estado = models.PositiveSmallIntegerField(
        _("estado"),
        choices=EstadoBorradorImpuestoDeclaracionChoices.choices,
        default=EstadoBorradorImpuestoDeclaracionChoices.BORRADOR,
        db_index=True,
    )
    calculado_en = models.DateTimeField(_("calculado en"), null=True, blank=True)
    marcado_definitivo_en = models.DateTimeField(
        _("marcado definitivo en"),
        null=True,
        blank=True,
    )
    marcado_definitivo_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="borradores_impuesto_definitivos",
        verbose_name=_("marcado definitivo por"),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="borradores_impuesto_creados",
        verbose_name=_("creado por"),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_borrador_impuesto_declaracion"
        verbose_name = _("declaración borrador impuesto")
        verbose_name_plural = _("declaraciones borrador impuesto")
        ordering = ["-anio", "-mes", "tipo_impuesto"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_impuesto", "anio", "mes"],
                name="uq_ctp_borrador_imp_decl_tipo_periodo",
            ),
        ]
        permissions = [
            (
                "borradorimpuestodeclaracion_generate",
                _("Generar previsualización borrador de impuestos"),
            ),
            (
                "borradorimpuestodeclaracion_definitivo",
                _("Marcar borrador de impuestos como definitivo"),
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.get_tipo_impuesto_display()} "
            f"{self.mes:02d}/{self.anio} ({self.get_estado_display()})"
        )

    @property
    def es_editable(self) -> bool:
        """``True`` si el borrador admite cálculo y edición manual."""
        return self.estado == EstadoBorradorImpuestoDeclaracionChoices.BORRADOR


@auditlog.register()
class BorradorImpuestoIcaActividad(models.Model):
    """
    Fila de actividad gravada en el reporte ICA (filas dinámicas HU-BI-001).

    Cada actividad agrupa las casillas B1–C3 del municipio/actividad económica.
    Los valores por casilla viven en :class:`BorradorImpuestoDeclaracionValor`
    con ``ica_actividad`` apuntando a este registro.

    Attributes:
        declaracion: Borrador ICA del período (solo ``tipo_impuesto=ICA``).
        orden: Orden de presentación (Actividad 1, 2, …).
        municipio: Municipio de la actividad.
        codigo_actividad: Código CIIU o clasificación municipal (opcional).
        descripcion: Etiqueta legible de la actividad.
    """

    declaracion = models.ForeignKey(
        BorradorImpuestoDeclaracion,
        on_delete=models.CASCADE,
        related_name="ica_actividades",
        verbose_name=_("declaración ICA"),
    )
    orden = models.PositiveIntegerField(_("orden"), default=1)
    municipio = models.CharField(_("municipio"), max_length=120)
    codigo_actividad = models.CharField(
        _("código actividad"),
        max_length=30,
        blank=True,
        default="",
    )
    descripcion = models.CharField(
        _("descripción"),
        max_length=200,
        blank=True,
        default="",
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_borrador_impuesto_ica_actividad"
        verbose_name = _("actividad ICA borrador impuesto")
        verbose_name_plural = _("actividades ICA borrador impuesto")
        ordering = ["declaracion_id", "orden", "id"]

    def __str__(self) -> str:
        return f"ICA act. {self.orden} — {self.municipio}"


@auditlog.register()
class BorradorImpuestoDeclaracionValor(models.Model):
    """
    Valor de una casilla dentro de una declaración/período.

    ``valor_manual`` con ``es_manual=True`` tiene prioridad sobre ``valor_calculado``
    en la previsualización (regla HU-BI-001).

    Attributes:
        declaracion: Cabecera del período.
        casilla: Renglón del formulario DIAN.
        ica_actividad: Actividad ICA (``null`` para IVA/350).
        valor_calculado: Resultado del motor PUC (nullable).
        valor_manual: Ajuste del usuario en preview (nullable).
        es_manual: Si ``True``, se muestra y exporta ``valor_manual``.
    """

    declaracion = models.ForeignKey(
        BorradorImpuestoDeclaracion,
        on_delete=models.CASCADE,
        related_name="valores",
        verbose_name=_("declaración"),
    )
    casilla = models.ForeignKey(
        BorradorImpuestoCasilla,
        on_delete=models.CASCADE,
        related_name="valores_declaracion",
        verbose_name=_("casilla"),
    )
    ica_actividad = models.ForeignKey(
        BorradorImpuestoIcaActividad,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="valores",
        verbose_name=_("actividad ICA"),
    )
    valor_calculado = models.DecimalField(
        _("valor calculado"),
        max_digits=21,
        decimal_places=2,
        null=True,
        blank=True,
    )
    valor_manual = models.DecimalField(
        _("valor manual"),
        max_digits=21,
        decimal_places=2,
        null=True,
        blank=True,
    )
    es_manual = models.BooleanField(_("es manual"), default=False)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_borrador_impuesto_declaracion_valor"
        verbose_name = _("valor declaración borrador impuesto")
        verbose_name_plural = _("valores declaración borrador impuesto")
        constraints = [
            models.UniqueConstraint(
                fields=["declaracion", "casilla"],
                condition=Q(ica_actividad__isnull=True),
                name="uq_ctp_borrador_imp_valor_sin_actividad",
            ),
            models.UniqueConstraint(
                fields=["declaracion", "casilla", "ica_actividad"],
                condition=Q(ica_actividad__isnull=False),
                name="uq_ctp_borrador_imp_valor_con_actividad",
            ),
        ]

    def __str__(self) -> str:
        return f"Valor {self.casilla_id} → decl {self.declaracion_id}"

    @property
    def valor_efectivo(self) -> Decimal | None:
        """
        Valor mostrado en preview y exportaciones.

        Prioridad: manual (si ``es_manual``) → calculado → ``None``.
        """
        if self.es_manual and self.valor_manual is not None:
            return self.valor_manual
        if self.valor_calculado is not None:
            return self.valor_calculado
        return None
