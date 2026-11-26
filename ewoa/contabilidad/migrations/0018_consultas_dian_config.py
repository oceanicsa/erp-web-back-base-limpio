"""Tabla ctp_consultas_dian_config — credenciales Consultas DIAN por empresa."""

import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0017_cuenta_base_retencion_cuenta_unica"),
    ]

    operations = [
        migrations.CreateModel(
            name="ConsultasDianConfig",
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
                (
                    "cedula_representante",
                    models.CharField(
                        max_length=30,
                        verbose_name="cédula del representante",
                    ),
                ),
                (
                    "correo_electronico",
                    models.EmailField(
                        blank=True,
                        default="",
                        max_length=254,
                        verbose_name="correo electrónico",
                    ),
                ),
                (
                    "contrasena_cifrada",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="Contraseña DIAN cifrada con Fernet. No exponer en API.",
                        verbose_name="contraseña cifrada",
                    ),
                ),
                (
                    "enviar_por_correo",
                    models.BooleanField(
                        default=False,
                        help_text="Preferencia por defecto: enviar archivo al correo tras consultar.",
                        verbose_name="enviar por correo",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True),
                ),
            ],
            options={
                "verbose_name": "configuración consultas DIAN",
                "verbose_name_plural": "configuraciones consultas DIAN",
                "db_table": "ctp_consultas_dian_config",
            },
        ),
    ]
