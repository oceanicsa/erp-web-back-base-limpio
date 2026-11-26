# Generated manually for ImportarCxcBancoCaja / ImportarCxcCuentaBancariaCaja

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0018_merge_20260622_0907"),
    ]

    operations = [
        migrations.CreateModel(
            name="ImportarCxcBancoCaja",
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
                    "imported",
                    models.BooleanField(default=False, verbose_name="imported"),
                ),
                ("descripcion", models.CharField(max_length=250)),
                (
                    "activo",
                    models.BooleanField(blank=True, default=True, null=True),
                ),
            ],
            options={
                "abstract": False,
            },
        ),
        migrations.CreateModel(
            name="ImportarCxcCuentaBancariaCaja",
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
                    "imported",
                    models.BooleanField(default=False, verbose_name="imported"),
                ),
                ("banco_caja_descripcion", models.CharField(max_length=250)),
                ("numero_cuenta", models.CharField(max_length=50)),
                (
                    "activo",
                    models.BooleanField(blank=True, default=True, null=True),
                ),
            ],
            options={
                "abstract": False,
            },
        ),
    ]
