# Generated manually: UVT en migración separada (no reemplazar 0001_initial de dev)

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            "contabilidad",
            "0004_documentoct_documentoctitem_saldocontable_and_more",
        ),
    ]

    operations = [
        migrations.CreateModel(
            name="Uvt",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "fecha",
                    models.DateField(db_index=True, unique=True, verbose_name="fecha"),
                ),
                (
                    "valor",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=20,
                        validators=[
                            django.core.validators.MinValueValidator(0.000001)
                        ],
                        verbose_name="valor",
                    ),
                ),
            ],
            options={
                "verbose_name": "UVT",
                "verbose_name_plural": "UVTs",
                "db_table": "ttp_uvt",
                "ordering": ["-fecha"],
                "permissions": [
                    ("uvt_export", "Exportar UVT"),
                    ("uvt_print", "Imprimir UVT"),
                ],
            },
        ),
    ]
