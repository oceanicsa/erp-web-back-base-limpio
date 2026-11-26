# Generated manually for depreciaciones Fase 1

import uuid
from decimal import Decimal

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("contabilidad", "0021_consultas_dian_auditoria_detalle"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReglaDepreciacionActivoFijo",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "uuid",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        editable=False,
                        unique=True,
                        verbose_name="uuid",
                    ),
                ),
                (
                    "codigo",
                    models.CharField(
                        db_index=True,
                        max_length=20,
                        unique=True,
                        verbose_name="código",
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(max_length=200, verbose_name="descripción"),
                ),
                (
                    "activo",
                    models.BooleanField(db_index=True, default=True, verbose_name="activo"),
                ),
                (
                    "vida_util_meses",
                    models.PositiveIntegerField(verbose_name="vida útil (meses)"),
                ),
                (
                    "coeficiente_anual",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=9,
                        verbose_name="coeficiente anual (%)",
                    ),
                ),
                (
                    "permite_lineal",
                    models.BooleanField(default=True, verbose_name="permite línea recta"),
                ),
                (
                    "permite_saldos_decrecientes",
                    models.BooleanField(
                        default=True,
                        verbose_name="permite saldos decrecientes",
                    ),
                ),
                ("orden", models.PositiveIntegerField(db_index=True, default=0, verbose_name="orden")),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado en"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "cuenta_acumulada",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reglas_depreciacion_acumulada",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta acumulada",
                    ),
                ),
                (
                    "cuenta_gasto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reglas_depreciacion_gasto",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta gasto",
                    ),
                ),
            ],
            options={
                "verbose_name": "regla depreciación activo fijo",
                "verbose_name_plural": "reglas depreciación activo fijo",
                "db_table": "ctp_regla_depreciacion_activo_fijo",
                "ordering": ["orden", "codigo"],
            },
        ),
        migrations.CreateModel(
            name="ActivoFijoDepreciacion",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(max_length=250, verbose_name="descripción"),
                ),
                ("fecha_adquisicion", models.DateField(verbose_name="fecha adquisición")),
                (
                    "valor_inicial",
                    models.DecimalField(
                        decimal_places=6, max_digits=21, verbose_name="valor inicial"
                    ),
                ),
                (
                    "valor_residual",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="valor residual",
                    ),
                ),
                (
                    "vida_util_meses",
                    models.PositiveIntegerField(verbose_name="vida útil (meses)"),
                ),
                (
                    "metodo_depreciacion",
                    models.PositiveSmallIntegerField(
                        choices=[(1, "Línea recta"), (2, "Saldos decrecientes")],
                        verbose_name="método depreciación",
                    ),
                ),
                (
                    "valor_libros",
                    models.DecimalField(
                        decimal_places=6, max_digits=21, verbose_name="valor en libros"
                    ),
                ),
                (
                    "meses_depreciados",
                    models.PositiveIntegerField(
                        default=0, verbose_name="meses depreciados"
                    ),
                ),
                (
                    "estado",
                    models.PositiveSmallIntegerField(
                        choices=[(1, "Activo"), (2, "Finalizado")],
                        db_index=True,
                        default=1,
                        verbose_name="estado",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado en"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "cuenta_acumulada",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="activos_fijos_depreciacion_acumulada",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta acumulada",
                    ),
                ),
                (
                    "cuenta_gasto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="activos_fijos_depreciacion_gasto",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta gasto",
                    ),
                ),
                (
                    "creado_por",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="activos_fijos_depreciacion_creados",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="creado por",
                    ),
                ),
                (
                    "regla_depreciacion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="activos_fijos",
                        to="contabilidad.regladepreciacionactivofijo",
                        verbose_name="tipo de activo",
                    ),
                ),
            ],
            options={
                "verbose_name": "activo fijo depreciación",
                "verbose_name_plural": "activos fijos depreciación",
                "db_table": "ctp_activo_fijo_depreciacion",
                "ordering": ["descripcion", "id"],
                "permissions": [
                    ("activofijodepreciacion_export", "Exportar activos fijos"),
                    ("activofijodepreciacion_print", "Imprimir activos fijos"),
                    ("depreciacionperiodo_generate", "Calcular/guardar depreciaciones"),
                ],
            },
        ),
        migrations.CreateModel(
            name="DepreciacionPeriodo",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "anio",
                    models.PositiveSmallIntegerField(db_index=True, verbose_name="año"),
                ),
                ("mes", models.PositiveSmallIntegerField(db_index=True, verbose_name="mes")),
                (
                    "cuota_depreciacion",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=21,
                        verbose_name="cuota depreciación",
                    ),
                ),
                (
                    "valor_libros_inicial",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=21,
                        verbose_name="valor libros inicial",
                    ),
                ),
                (
                    "valor_libros_final",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=21,
                        verbose_name="valor libros final",
                    ),
                ),
                (
                    "metodo_depreciacion",
                    models.PositiveSmallIntegerField(
                        choices=[(1, "Línea recta"), (2, "Saldos decrecientes")],
                        verbose_name="método depreciación",
                    ),
                ),
                (
                    "estado",
                    models.PositiveSmallIntegerField(
                        choices=[(1, "Guardado"), (2, "Contabilizado")],
                        db_index=True,
                        default=1,
                        verbose_name="estado",
                    ),
                ),
                (
                    "fecha_calculo",
                    models.DateTimeField(auto_now_add=True, verbose_name="fecha cálculo"),
                ),
                (
                    "activo_fijo",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="periodos",
                        to="contabilidad.activofijodepreciacion",
                        verbose_name="activo fijo",
                    ),
                ),
                (
                    "calculado_por",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="depreciaciones_periodo_calculadas",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="calculado por",
                    ),
                ),
                (
                    "documento_ct",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="depreciaciones_periodo",
                        to="contabilidad.documentoct",
                        verbose_name="documento contable",
                    ),
                ),
            ],
            options={
                "verbose_name": "depreciación periodo",
                "verbose_name_plural": "depreciaciones periodo",
                "db_table": "ctp_depreciacion_periodo",
                "ordering": ["-anio", "-mes", "activo_fijo_id"],
            },
        ),
        migrations.AddConstraint(
            model_name="depreciacionperiodo",
            constraint=models.UniqueConstraint(
                fields=("activo_fijo", "anio", "mes"),
                name="uq_ctp_depreciacion_periodo_activo_anio_mes",
            ),
        ),
    ]
