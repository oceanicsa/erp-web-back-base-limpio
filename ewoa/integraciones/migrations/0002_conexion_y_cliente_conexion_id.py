# Generated manually for pasarela spec §8

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("integraciones", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="integracioncliente",
            name="conexion_id",
            field=models.UUIDField(
                blank=True,
                db_index=True,
                help_text="UUID de integracion_conexion en la BD tenant.",
                null=True,
            ),
        ),
        migrations.CreateModel(
            name="IntegracionConexion",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "modo",
                    models.CharField(
                        choices=[("salida", "Salida"), ("entrada", "Entrada")],
                        default="entrada",
                        max_length=16,
                    ),
                ),
                ("entidad", models.CharField(db_index=True, max_length=40)),
                (
                    "metodo",
                    models.CharField(
                        choices=[
                            ("push", "Push"),
                            ("pull", "Pull"),
                            ("api", "API lectura"),
                        ],
                        default="push",
                        max_length=16,
                    ),
                ),
                ("nombre", models.CharField(max_length=120)),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("borrador", "Borrador"),
                            ("activa", "Activa"),
                            ("pausada", "Pausada"),
                            ("error", "Error"),
                            ("revocada", "Revocada"),
                        ],
                        default="activa",
                        max_length=16,
                    ),
                ),
                (
                    "credencial_client_id",
                    models.CharField(blank=True, db_index=True, max_length=64),
                ),
                (
                    "esquema_version",
                    models.CharField(blank=True, default="v1", max_length=32),
                ),
                ("filtros_alcance", models.JSONField(blank=True, default=dict)),
            ],
            options={
                "verbose_name": "Conexión de integración",
                "verbose_name_plural": "Conexiones de integración",
                "db_table": "integracion_conexion",
                "indexes": [
                    models.Index(
                        fields=["modo", "entidad", "estado"],
                        name="integracion_con_modo_idx",
                    )
                ],
            },
        ),
    ]
