# Parametrización asiento depreciación + permisos

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0040_af_iva_foto_depreciacion_maestro"),
    ]

    operations = [
        migrations.CreateModel(
            name="ParametrizacionAsientoDepreciacion",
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
                    "activo",
                    models.BooleanField(default=True, verbose_name="activo"),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True),
                ),
                (
                    "nombre",
                    models.CharField(max_length=120, verbose_name="nombre"),
                ),
                (
                    "tipo_activo_fijo",
                    models.ForeignKey(
                        blank=True,
                        db_index=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="parametrizaciones_asiento_depreciacion",
                        to="contabilidad.regladepreciacionactivofijo",
                        verbose_name="tipo de activo fijo",
                    ),
                ),
            ],
            options={
                "verbose_name": "parametrización asiento depreciación",
                "verbose_name_plural": "parametrizaciones asiento depreciación",
                "db_table": "ctp_parametrizacion_asiento_depreciacion",
                "ordering": ["nombre", "id"],
                "permissions": [
                    (
                        "parametrizacionasientodepreciacion_export",
                        "Exportar parametrización asiento depreciación",
                    ),
                    (
                        "parametrizacionasientodepreciacion_print",
                        "Imprimir parametrización asiento depreciación",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="ParametrizacionAsientoDepreciacionLinea",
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
                    "orden",
                    models.PositiveSmallIntegerField(default=1, verbose_name="orden"),
                ),
                (
                    "naturaleza",
                    models.CharField(
                        choices=[("D", "Débito"), ("C", "Crédito")],
                        max_length=1,
                        verbose_name="naturaleza",
                    ),
                ),
                (
                    "tipo_valor",
                    models.CharField(
                        choices=[
                            ("CUOTA", "100 % de la cuota"),
                            ("PORCENTAJE", "Porcentaje de la cuota"),
                        ],
                        default="CUOTA",
                        max_length=12,
                        verbose_name="tipo de valor",
                    ),
                ),
                (
                    "porcentaje",
                    models.DecimalField(
                        blank=True,
                        decimal_places=4,
                        help_text="Obligatorio si tipo_valor = PORCENTAJE (0 < % ≤ 100).",
                        max_digits=8,
                        null=True,
                        verbose_name="porcentaje",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="lineas_param_asiento_depreciacion",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable",
                    ),
                ),
                (
                    "parametrizacion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="lineas",
                        to="contabilidad.parametrizacionasientodepreciacion",
                        verbose_name="parametrización",
                    ),
                ),
            ],
            options={
                "verbose_name": "línea parametrización asiento depreciación",
                "verbose_name_plural": "líneas parametrización asiento depreciación",
                "db_table": "ctp_parametrizacion_asiento_depreciacion_linea",
                "ordering": ["orden", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="parametrizacionasientodepreciacion",
            constraint=models.UniqueConstraint(
                condition=models.Q(activo=True, tipo_activo_fijo__isnull=False),
                fields=("tipo_activo_fijo",),
                name="uniq_param_asiento_dep_tipo_activo",
            ),
        ),
    ]
