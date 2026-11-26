# Config ReteICA: default empresa + overrides por gasto/tipo inventario.

from django.db import migrations, models
import django.core.validators


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0049_gasto_retencion_cuenta_contable"),
    ]

    operations = [
        migrations.CreateModel(
            name="ConfigReteIcaEmpresa",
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
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "pct_ica",
                    models.DecimalField(
                        decimal_places=6,
                        default="1.000000",
                        help_text="Porcentaje (1.000000 = 1%). Default 1% si no hay override.",
                        max_digits=10,
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="% ICA",
                    ),
                ),
                (
                    "modificado_por_usuario",
                    models.BooleanField(
                        default=False,
                        help_text=(
                            "Si es True, un cambio del default en Admin no "
                            "actualiza este valor."
                        ),
                        verbose_name="modificado por el usuario",
                    ),
                ),
                (
                    "registro_unico",
                    models.BooleanField(
                        default=True,
                        editable=False,
                        verbose_name="registro único",
                    ),
                ),
            ],
            options={
                "verbose_name": "config reteICA empresa",
                "verbose_name_plural": "config reteICA empresa",
                "db_table": "ttp_config_rete_ica_empresa",
                "ordering": ["id"],
                "permissions": [
                    (
                        "configreteicaempresa_export",
                        "Exportar config reteICA empresa",
                    ),
                    (
                        "configreteicaempresa_print",
                        "Imprimir config reteICA empresa",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="configreteicaempresa",
            constraint=models.UniqueConstraint(
                fields=("registro_unico",),
                name="uq_ttp_config_rete_ica_empresa_singleton",
            ),
        ),
        migrations.CreateModel(
            name="ConfigReteIca",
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
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "tipo",
                    models.CharField(
                        choices=[
                            ("gasto", "Gasto"),
                            ("tipo_inventario", "Tipo de inventario"),
                        ],
                        db_index=True,
                        max_length=32,
                        verbose_name="tipo",
                    ),
                ),
                (
                    "referencia_id",
                    models.PositiveIntegerField(
                        db_index=True,
                        help_text="ID de gasto o tipo de inventario según tipo.",
                        verbose_name="referencia",
                    ),
                ),
                (
                    "pct_ica",
                    models.DecimalField(
                        decimal_places=6,
                        help_text="Porcentaje (1.000000 = 1%).",
                        max_digits=10,
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="% ICA",
                    ),
                ),
            ],
            options={
                "verbose_name": "config reteICA",
                "verbose_name_plural": "configs reteICA",
                "db_table": "ttp_config_rete_ica",
                "ordering": ["tipo", "referencia_id"],
                "permissions": [
                    ("configreteica_export", "Exportar configs reteICA"),
                    ("configreteica_print", "Imprimir configs reteICA"),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="configreteica",
            constraint=models.UniqueConstraint(
                fields=("tipo", "referencia_id"),
                name="uq_ttp_config_rete_ica_tipo_referencia",
            ),
        ),
    ]
