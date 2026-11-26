from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cxc", "0004_alter_recibocuentabancaria_excel"),
        ("inventory", "0045_alter_documento_precuenta_generada"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReciboFacturaPagada",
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
                    "valor_pagado",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=20,
                        validators=[
                            django.core.validators.MinValueValidator(Decimal("0.000001"))
                        ],
                        verbose_name="valor pagado",
                    ),
                ),
                (
                    "valor_descuento",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=20,
                        validators=[
                            django.core.validators.MinValueValidator(Decimal("0"))
                        ],
                        verbose_name="valor descuento",
                    ),
                ),
                (
                    "valor_retefuente",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=20,
                        validators=[
                            django.core.validators.MinValueValidator(Decimal("0"))
                        ],
                        verbose_name="valor retefuente",
                    ),
                ),
                (
                    "valor_reteica",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=20,
                        validators=[
                            django.core.validators.MinValueValidator(Decimal("0"))
                        ],
                        verbose_name="valor reteica",
                    ),
                ),
                (
                    "ajuste_al_peso",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=20,
                        verbose_name="ajuste al peso",
                    ),
                ),
                (
                    "documento",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="recibo_factura_pagada",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
                (
                    "recibo_caja",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="facturas_pagadas",
                        to="cxc.recibocaja",
                        verbose_name="recibo de caja",
                    ),
                ),
            ],
            options={
                "verbose_name": "recibo factura pagada",
                "verbose_name_plural": "recibos facturas pagadas",
                "db_table": "ccm_recibo_factura_pagada",
                "ordering": ["recibo_caja", "id"],
            },
        ),
    ]
