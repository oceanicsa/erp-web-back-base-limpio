# Generated manually for Oceanic Wrapped mensual

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0017_oceanic_proposito_semanal"),
    ]

    operations = [
        migrations.CreateModel(
            name="OceanicWrappedEntrega",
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
                ("mes_key", models.CharField(max_length=7, unique=True)),
                ("mes_nombre", models.CharField(max_length=32)),
                ("mes_siguiente_nombre", models.CharField(max_length=32)),
                ("datos", models.JSONField(default=dict)),
                ("entregado_en", models.DateTimeField()),
                ("movimientos_mes", models.PositiveIntegerField(default=0)),
            ],
            options={
                "verbose_name": "Oceanic Wrapped mensual",
                "verbose_name_plural": "Oceanic Wrapped mensuales",
                "db_table": "oceanic_wrapped_entrega",
            },
        ),
        migrations.CreateModel(
            name="OceanicWrappedVisto",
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
                ("visto_en", models.DateTimeField(auto_now_add=True)),
                (
                    "entrega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vistos",
                        to="users.oceanicwrappedentrega",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="oceanic_wrapped_vistos",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Oceanic Wrapped visto",
                "verbose_name_plural": "Oceanic Wrapped vistos",
                "db_table": "oceanic_wrapped_visto",
                "unique_together": {("usuario", "entrega")},
            },
        ),
    ]
