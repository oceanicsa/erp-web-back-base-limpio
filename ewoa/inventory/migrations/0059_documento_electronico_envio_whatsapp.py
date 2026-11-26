# Generated manually for WhatsApp send log

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0058_producto_detalles"),
    ]

    operations = [
        migrations.CreateModel(
            name="DocumentoElectronicoEnvioWhatsapp",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True,
                        verbose_name="fecha de creación",
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True,
                        verbose_name="fecha de actualización",
                    ),
                ),
                ("telefono_destino", models.CharField(max_length=50)),
                ("exito", models.BooleanField(default=False)),
                ("mensaje", models.TextField(blank=True, null=True)),
                (
                    "documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="envios_whatsapp",
                        to="inventory.documento",
                    ),
                ),
                (
                    "documento_electronico",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="envios_whatsapp",
                        to="inventory.documentoelectronico",
                    ),
                ),
            ],
            options={
                "verbose_name": "envío WhatsApp documento electrónico",
                "verbose_name_plural": "envíos WhatsApp documento electrónico",
                "db_table": "inm_documento_electr_envio_whatsapp",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="documentoelectronicoenviowhatsapp",
            index=models.Index(
                fields=["documento_electronico", "-created_at"],
                name="inm_doc_el_wa_de_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="documentoelectronicoenviowhatsapp",
            index=models.Index(
                fields=["documento", "-created_at"],
                name="inm_doc_el_wa_doc_idx",
            ),
        ),
    ]
