from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0016_forma_pago_y_tipo_documento_campos"),
    ]

    operations = [
        migrations.CreateModel(
            name="ImportarCarteraCxc",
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
                ("numero_factura", models.CharField(max_length=50)),
                ("fecha_vencimiento", models.DateField()),
                ("tercero_identificacion", models.CharField(max_length=50)),
                ("saldo", models.DecimalField(decimal_places=6, max_digits=21)),
                (
                    "anticipos",
                    models.DecimalField(
                        blank=True, decimal_places=6, max_digits=21, null=True
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="ImportarCarteraCxp",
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
                ("numero_factura", models.CharField(max_length=50)),
                ("fecha_vencimiento", models.DateField()),
                ("tercero_identificacion", models.CharField(max_length=50)),
                ("saldo", models.DecimalField(decimal_places=6, max_digits=21)),
                (
                    "anticipos",
                    models.DecimalField(
                        blank=True, decimal_places=6, max_digits=21, null=True
                    ),
                ),
            ],
        ),
    ]
