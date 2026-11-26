# Generated manually for OceanicRachaVentas

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0014_oceaniclogro"),
    ]

    operations = [
        migrations.AlterField(
            model_name="oceaniclogro",
            name="codigo",
            field=models.CharField(
                choices=[
                    ("primera_venta", "Primera venta registrada"),
                    ("racha_10_ventas", "Constante"),
                ],
                max_length=64,
                unique=True,
            ),
        ),
        migrations.CreateModel(
            name="OceanicRachaVentas",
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
                ("contador_actual", models.PositiveSmallIntegerField(default=0)),
                ("ultima_venta_en", models.DateTimeField(blank=True, null=True)),
                ("rachas_completadas", models.PositiveIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "racha de ventas Oceanic",
                "verbose_name_plural": "rachas de ventas Oceanic",
                "db_table": "oceanic_racha_ventas",
            },
        ),
    ]
