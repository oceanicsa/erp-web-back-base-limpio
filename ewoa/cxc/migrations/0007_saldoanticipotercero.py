from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("common", "0001_initial"),
        ("cxc", "0006_recibofacturapagada_documento_fk"),
    ]

    operations = [
        migrations.CreateModel(
            name="SaldoAnticipoTercero",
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
                    "anio",
                    models.PositiveSmallIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(2000),
                            django.core.validators.MaxValueValidator(2999),
                        ],
                        verbose_name="año",
                    ),
                ),
                (
                    "mes",
                    models.PositiveSmallIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(13),
                        ],
                        verbose_name="mes",
                    ),
                ),
                (
                    "saldo",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                        verbose_name="saldo",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        db_index=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="cxc_saldos_anticipo",
                        to="common.tercero",
                        verbose_name="tercero",
                    ),
                ),
            ],
            options={
                "verbose_name": "saldo anticipo tercero",
                "verbose_name_plural": "saldos anticipo tercero",
                "db_table": "cce_saldo_anticipo_tercero",
            },
        ),
        migrations.AddConstraint(
            model_name="saldoanticipotercero",
            constraint=models.UniqueConstraint(
                fields=("anio", "mes", "tercero"),
                name="cxc_uq_saldo_anticipo_anio_mes_tercero",
            ),
        ),
        migrations.AddIndex(
            model_name="saldoanticipotercero",
            index=models.Index(
                fields=["anio", "mes", "tercero"],
                name="cce_saldo_a_anio_9739f2_idx",
            ),
        ),
    ]
