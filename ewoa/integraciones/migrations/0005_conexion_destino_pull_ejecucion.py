# Pasarela: destino HTTP, mapeo de campos, historial de ejecuciones

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            "integraciones",
            "0005_integracionconexion_cursor",
        ),
    ]

    operations = [
        migrations.CreateModel(
            name="IntegracionConexionDestino",
            fields=[
                (
                    "conexion",
                    models.OneToOneField(
                        on_delete=models.deletion.CASCADE,
                        primary_key=True,
                        related_name="destino",
                        serialize=False,
                        to="integraciones.integracionconexion",
                    ),
                ),
                ("url_base", models.CharField(max_length=500)),
                ("endpoint", models.CharField(blank=True, default="", max_length=300)),
                (
                    "metodo_http",
                    models.CharField(
                        choices=[("GET", "GET"), ("POST", "POST")],
                        default="GET",
                        max_length=8,
                    ),
                ),
                (
                    "tipo_auth",
                    models.CharField(
                        choices=[
                            ("none", "Sin autenticación"),
                            ("api_key", "API Key"),
                            ("bearer", "Bearer"),
                            ("basic", "Basic"),
                        ],
                        default="none",
                        max_length=16,
                    ),
                ),
                (
                    "credenciales_cifradas",
                    models.TextField(blank=True, default=""),
                ),
                ("paginacion", models.JSONField(blank=True, default=dict)),
                ("ruta_datos", models.CharField(blank=True, default="", max_length=200)),
                (
                    "filtro_incremental",
                    models.CharField(blank=True, default="", max_length=500),
                ),
                (
                    "secreto_firma_cifrado",
                    models.TextField(blank=True, default=""),
                ),
            ],
            options={"db_table": "integracion_conexion_destino"},
        ),
        migrations.CreateModel(
            name="IntegracionConexionCampo",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("campo_oceanic", models.CharField(max_length=80)),
                ("obligatorio", models.BooleanField(default=False)),
                ("habilitado", models.BooleanField(default=True)),
                (
                    "tipo_origen",
                    models.CharField(
                        choices=[
                            ("campo", "Campo en JSON origen"),
                            ("fijo", "Valor fijo"),
                            ("equivalencia", "Tabla de equivalencias"),
                        ],
                        default="campo",
                        max_length=16,
                    ),
                ),
                ("origen", models.CharField(blank=True, default="", max_length=300)),
                ("equivalencias", models.JSONField(blank=True, default=dict)),
                (
                    "conexion",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="campos",
                        to="integraciones.integracionconexion",
                    ),
                ),
            ],
            options={"db_table": "integracion_conexion_campo"},
        ),
        migrations.AddConstraint(
            model_name="integracionconexioncampo",
            constraint=models.UniqueConstraint(
                fields=("conexion", "campo_oceanic"),
                name="integracion_conexion_campo_uq",
            ),
        ),
        migrations.CreateModel(
            name="IntegracionEjecucion",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                (
                    "modo_ejecucion",
                    models.CharField(
                        choices=[
                            ("manual", "Manual"),
                            ("programado", "Programado"),
                            ("api", "API"),
                            ("push", "Push"),
                        ],
                        default="manual",
                        max_length=16,
                    ),
                ),
                ("usuario_id", models.IntegerField(blank=True, null=True)),
                ("inicio", models.DateTimeField(auto_now_add=True)),
                ("fin", models.DateTimeField(blank=True, null=True)),
                (
                    "resultado",
                    models.CharField(
                        choices=[
                            ("en_proceso", "En proceso"),
                            ("exitosa", "Exitosa"),
                            ("parcial", "Parcial"),
                            ("fallida", "Fallida"),
                        ],
                        default="en_proceso",
                        max_length=16,
                    ),
                ),
                ("total", models.PositiveIntegerField(default=0)),
                ("exitosos", models.PositiveIntegerField(default=0)),
                ("fallidos", models.PositiveIntegerField(default=0)),
                ("omitidos", models.PositiveIntegerField(default=0)),
                ("alcance", models.JSONField(blank=True, default=dict)),
                ("error_general", models.TextField(blank=True, default="")),
                ("trace_id", models.CharField(blank=True, default="", max_length=64)),
                (
                    "conexion",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="ejecuciones",
                        to="integraciones.integracionconexion",
                    ),
                ),
            ],
            options={
                "db_table": "integracion_ejecucion",
                "ordering": ["-inicio"],
            },
        ),
        migrations.CreateModel(
            name="IntegracionEjecucionItem",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("secuencia", models.PositiveIntegerField(default=0)),
                ("referencia", models.CharField(blank=True, default="", max_length=120)),
                ("registro_id", models.BigIntegerField(blank=True, null=True)),
                (
                    "accion",
                    models.CharField(
                        choices=[
                            ("creado", "Creado"),
                            ("actualizado", "Actualizado"),
                            ("enviado", "Enviado"),
                            ("omitido", "Omitido"),
                            ("consultado", "Consultado"),
                        ],
                        default="omitido",
                        max_length=16,
                    ),
                ),
                (
                    "resultado",
                    models.CharField(
                        choices=[
                            ("ok", "Ok"),
                            ("rechazado", "Rechazado"),
                            ("fallido", "Fallido"),
                        ],
                        default="fallido",
                        max_length=16,
                    ),
                ),
                ("error_codigo", models.CharField(blank=True, default="", max_length=64)),
                ("error_detalle", models.TextField(blank=True, default="")),
                ("mensaje_id", models.UUIDField(blank=True, null=True)),
                ("duracion_ms", models.PositiveIntegerField(blank=True, null=True)),
                (
                    "ejecucion",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="items",
                        to="integraciones.integracionejecucion",
                    ),
                ),
            ],
            options={
                "db_table": "integracion_ejecucion_item",
                "ordering": ["secuencia"],
            },
        ),
    ]
