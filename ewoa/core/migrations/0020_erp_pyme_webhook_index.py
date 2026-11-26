# Índice global webhook ERP Pyme (BD default) — token en URL.

import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0019_alter_configuraciongeneral_valor_texto"),
    ]

    operations = [
        migrations.CreateModel(
            name="ErpPymeWebhookIndex",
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
                        related_name="erp_pyme_webhook_index",
                        to="core.suscriptorempresa",
                        verbose_name="empresa",
                    ),
                ),
            ],
            options={
                "verbose_name": "índice webhook ERP Pyme",
                "verbose_name_plural": "índices webhook ERP Pyme",
                "db_table": "ctp_erp_pyme_webhook_index",
            },
        ),
    ]
