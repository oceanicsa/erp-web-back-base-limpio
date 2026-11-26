# Generated manually for diploma primer mes Oceanic

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0018_oceanic_wrapped_mensual"),
    ]

    operations = [
        migrations.CreateModel(
            name="OceanicDiplomaPrimerMes",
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
                    "estado",
                    models.CharField(
                        choices=[
                            ("entregado", "Diploma entregado"),
                            ("reactivacion", "Reactivación sin diploma"),
                        ],
                        max_length=16,
                    ),
                ),
                ("nombre_negocio", models.CharField(max_length=255)),
                ("fecha_inicio", models.DateField()),
                ("movimientos_periodo", models.PositiveIntegerField(default=0)),
                ("procesado_en", models.DateTimeField()),
                ("datos_extra", models.JSONField(blank=True, default=dict)),
            ],
            options={
                "verbose_name": "diploma primer mes Oceanic",
                "verbose_name_plural": "diplomas primer mes Oceanic",
                "db_table": "oceanic_diploma_primer_mes",
            },
        ),
        migrations.CreateModel(
            name="OceanicDiplomaNotificacionVisto",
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
                    "diploma",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="notificaciones_vistas",
                        to="users.oceanicdiplomaprimermes",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="diploma_notificaciones_vistas",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "notificación diploma vista",
                "verbose_name_plural": "notificaciones diploma vistas",
                "db_table": "oceanic_diploma_notificacion_visto",
                "unique_together": {("usuario", "diploma")},
            },
        ),
    ]
