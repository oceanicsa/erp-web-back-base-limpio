from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="WooCommerceSyncLog",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "operacion",
                    models.CharField(
                        choices=[
                            ("webhooks", "Webhooks"),
                            ("productos", "Productos"),
                            ("imagenes", "Imágenes"),
                            ("pedido_webhook", "Pedido (webhook entrante)"),
                        ],
                        max_length=32,
                        verbose_name="operación",
                    ),
                ),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("pendiente", "Pendiente"),
                            ("procesando", "Procesando"),
                            ("completado", "Completado"),
                            ("error", "Error"),
                        ],
                        default="pendiente",
                        max_length=16,
                        verbose_name="estado",
                    ),
                ),
                ("parametros", models.JSONField(blank=True, default=dict, verbose_name="parámetros")),
                ("respuesta", models.JSONField(blank=True, default=dict, verbose_name="respuesta")),
                ("error_mensaje", models.TextField(blank=True, null=True, verbose_name="error")),
                ("duracion_ms", models.PositiveIntegerField(blank=True, null=True, verbose_name="duración (ms)")),
                (
                    "usuario_username",
                    models.CharField(blank=True, max_length=150, null=True, verbose_name="usuario"),
                ),
            ],
            options={
                "verbose_name": "log sincronización WooCommerce",
                "verbose_name_plural": "logs sincronización WooCommerce",
                "db_table": "woo_sync_log",
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(fields=["operacion", "estado"], name="woo_sync_lo_operaci_idx"),
                    models.Index(fields=["-created_at"], name="woo_sync_lo_created_idx"),
                ],
            },
        ),
    ]
