# Generated manually for OceanicLogro

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0013_usuariotutorialprogreso"),
    ]

    operations = [
        migrations.CreateModel(
            name="OceanicLogro",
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
                    "codigo",
                    models.CharField(
                        choices=[
                            (
                                "primera_venta",
                                "Primera venta registrada",
                            )
                        ],
                        max_length=64,
                        unique=True,
                    ),
                ),
                ("fecha_obtenido", models.DateTimeField()),
                ("documento_id", models.IntegerField(blank=True, null=True)),
                ("modal_visto", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "usuario_disparador",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="logros_disparados",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "logro Oceanic",
                "verbose_name_plural": "logros Oceanic",
                "db_table": "oceanic_logro",
            },
        ),
    ]
