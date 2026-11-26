# Generated manually

import django.db.models.deletion
from decimal import Decimal

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("pos", "0008_poskdsitemeliminado"),
    ]

    operations = [
        migrations.CreateModel(
            name="PosControlDiario",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("fecha", models.DateField(db_index=True, verbose_name="fecha")),
                (
                    "esta_aperturado",
                    models.BooleanField(default=False, verbose_name="está aperturado"),
                ),
                (
                    "fecha_hora_aperturado",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="fecha y hora aperturado"
                    ),
                ),
                (
                    "fecha_hora_cerrado",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="fecha y hora cerrado"
                    ),
                ),
                (
                    "base_inicial",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=20,
                        verbose_name="base inicial",
                    ),
                ),
                (
                    "bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="pos_controles_diarios",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
                (
                    "usuario_aperturo",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="pos_controles_diarios_apertura",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario aperturó",
                    ),
                ),
                (
                    "usuario_cerro",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="pos_controles_diarios_cierre",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario cerró",
                    ),
                ),
            ],
            options={
                "verbose_name": "control diario POS",
                "verbose_name_plural": "controles diarios POS",
                "db_table": "pos_control_diario",
                "ordering": ["-fecha", "bodega_id"],
            },
        ),
        migrations.AddConstraint(
            model_name="poscontroldiario",
            constraint=models.UniqueConstraint(
                fields=("fecha", "bodega"),
                name="pos_control_diario_fecha_bodega_uniq",
            ),
        ),
    ]
