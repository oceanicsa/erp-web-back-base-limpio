import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0013_denominacionesefectivo"),
        ("pos_qr", "0002_rename_pos_qr_tabl_is_acti_idx_pos_qr_tabl_is_acti_82ec1c_idx_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="PasarelaWompiConfig",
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
                    "ambiente",
                    models.CharField(
                        choices=[
                            ("sandbox", "Sandbox (pruebas)"),
                            ("production", "Producción"),
                        ],
                        default="sandbox",
                        max_length=20,
                        verbose_name="ambiente",
                    ),
                ),
                (
                    "llave_publica",
                    models.CharField(
                        blank=True,
                        default="",
                        help_text="pub_test_… / pub_prod_… (visible).",
                        max_length=255,
                        verbose_name="llave pública",
                    ),
                ),
                (
                    "llave_privada_cifrada",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="prv_… cifrada con Fernet. No exponer en API.",
                        verbose_name="llave privada cifrada",
                    ),
                ),
                (
                    "llave_eventos_cifrada",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="Secret de eventos/webhook cifrado. No exponer en API.",
                        verbose_name="llave de eventos cifrada",
                    ),
                ),
                (
                    "integrity_secret_cifrado",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="Secret de integridad Widget (opcional) cifrado.",
                        verbose_name="integrity secret cifrado",
                    ),
                ),
                (
                    "webhook_token",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        help_text="Identificador único en la URL pública del webhook.",
                        unique=True,
                        verbose_name="token webhook",
                    ),
                ),
                (
                    "validado_en",
                    models.DateTimeField(
                        blank=True,
                        help_text="Última validación exitosa contra Wompi.",
                        null=True,
                        verbose_name="validado en",
                    ),
                ),
                (
                    "comercio_nombre",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=255,
                        verbose_name="nombre comercio Wompi",
                    ),
                ),
                (
                    "comercio_email",
                    models.EmailField(
                        blank=True,
                        default="",
                        max_length=254,
                        verbose_name="email comercio Wompi",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "configuración pasarela Wompi",
                "verbose_name_plural": "configuraciones pasarela Wompi",
                "db_table": "pos_qr_pasarela_wompi_config",
            },
        ),
        migrations.CreateModel(
            name="PasarelaWompiWebhookIndex",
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
                    "webhook_token",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        unique=True,
                        verbose_name="token webhook",
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "empresa",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pasarela_wompi_webhook_index",
                        to="core.suscriptorempresa",
                        verbose_name="empresa",
                    ),
                ),
            ],
            options={
                "verbose_name": "índice webhook Wompi",
                "verbose_name_plural": "índices webhook Wompi",
                "db_table": "pos_qr_pasarela_wompi_webhook_index",
            },
        ),
    ]
