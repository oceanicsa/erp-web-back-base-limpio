from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("woocommerce", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="EcommerceConnection",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "platform",
                    models.CharField(
                        choices=[("woocommerce", "WooCommerce"), ("shopify", "Shopify")],
                        default="woocommerce",
                        max_length=32,
                        verbose_name="plataforma",
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("disconnected", "Desconectado"),
                            ("active", "Activo"),
                            ("paused", "Pausado"),
                            ("error", "Error"),
                        ],
                        default="disconnected",
                        max_length=16,
                        verbose_name="estado",
                    ),
                ),
                (
                    "store_url",
                    models.CharField(blank=True, default="", max_length=500, verbose_name="URL de la tienda"),
                ),
                (
                    "credentials_encrypted",
                    models.TextField(blank=True, default="", verbose_name="credenciales cifradas"),
                ),
                (
                    "webhook_secret_encrypted",
                    models.TextField(blank=True, default="", verbose_name="secreto webhook cifrado"),
                ),
                ("sync_productos", models.BooleanField(default=True, verbose_name="sincronizar productos")),
                ("sync_terceros", models.BooleanField(default=False, verbose_name="sincronizar terceros")),
                (
                    "sync_transacciones",
                    models.BooleanField(default=True, verbose_name="sincronizar transacciones"),
                ),
                (
                    "sync_schedule_enabled",
                    models.BooleanField(default=False, verbose_name="job programado habilitado"),
                ),
                (
                    "sync_schedule_time",
                    models.TimeField(blank=True, null=True, verbose_name="hora del job diario"),
                ),
                ("batch_limit", models.PositiveSmallIntegerField(default=100, verbose_name="tamaño de lote")),
                ("precio_numero", models.PositiveSmallIntegerField(default=1, verbose_name="número de precio ERP")),
                (
                    "registrar_categorias_grupos",
                    models.BooleanField(default=False, verbose_name="grupos como categorías Woo"),
                ),
                (
                    "bodegas_stock_ids",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=500,
                        verbose_name="IDs bodegas para stock (coma)",
                    ),
                ),
                (
                    "last_sync_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="última sincronización"),
                ),
                (
                    "last_sync_status",
                    models.CharField(
                        blank=True,
                        choices=[("success", "Exitoso"), ("error", "Error"), ("running", "En ejecución")],
                        default="",
                        max_length=16,
                        verbose_name="estado última sync",
                    ),
                ),
                (
                    "last_sync_summary",
                    models.JSONField(blank=True, default=dict, verbose_name="resumen última sync"),
                ),
                (
                    "last_connection_test_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="última prueba de conexión"),
                ),
                (
                    "last_connection_test_ok",
                    models.BooleanField(blank=True, null=True, verbose_name="última prueba exitosa"),
                ),
                ("error_message", models.TextField(blank=True, default="", verbose_name="último error")),
                ("connected_at", models.DateTimeField(blank=True, null=True, verbose_name="conectado el")),
                ("paused_at", models.DateTimeField(blank=True, null=True, verbose_name="pausado el")),
                (
                    "disconnected_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="desconectado el"),
                ),
            ],
            options={
                "verbose_name": "conexión e-commerce",
                "verbose_name_plural": "conexiones e-commerce",
                "db_table": "woo_ecommerce_connection",
            },
        ),
    ]
