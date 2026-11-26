# IncFolio: folios adquiridos (inc_folio)

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_empresacertificadodigital"),
    ]

    operations = [
        migrations.CreateModel(
            name="IncFolio",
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
                ("fecha", models.DateField(verbose_name="fecha")),
                (
                    "folios_adquiridos",
                    models.PositiveIntegerField(
                        validators=[django.core.validators.MinValueValidator(1)],
                        verbose_name="folios adquiridos",
                    ),
                ),
                (
                    "factura_venta",
                    models.CharField(
                        db_index=True,
                        max_length=50,
                        verbose_name="factura de venta",
                    ),
                ),
                (
                    "observaciones",
                    models.TextField(
                        blank=True,
                        null=True,
                        verbose_name="observaciones",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True,
                        verbose_name="fecha de creación",
                    ),
                ),
            ],
            options={
                "verbose_name": "inc folio",
                "verbose_name_plural": "inc folios",
                "db_table": "inc_folio",
                "ordering": ["-fecha", "-created_at"],
            },
        ),
    ]
