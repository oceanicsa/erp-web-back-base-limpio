from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0021_merge_20260902_1523"),
    ]

    operations = [
        migrations.CreateModel(
            name="ImportarSaldosContabilidad",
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
                ("imported", models.BooleanField(default=False, verbose_name="imported")),
                ("cuenta_contable", models.CharField(max_length=30)),
                ("saldo", models.DecimalField(decimal_places=6, max_digits=21)),
                ("naturaleza", models.CharField(max_length=1)),
                (
                    "tercero_identificacion",
                    models.CharField(blank=True, default="", max_length=50),
                ),
                (
                    "centro_costo_descripcion",
                    models.CharField(blank=True, default="", max_length=250),
                ),
                (
                    "tarifa",
                    models.DecimalField(
                        blank=True, decimal_places=6, max_digits=21, null=True
                    ),
                ),
            ],
        ),
    ]
