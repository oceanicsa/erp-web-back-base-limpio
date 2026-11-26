from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0097_documento_qr_pagado"),
        ("pos_qr", "0003_pasarela_wompi_config"),
    ]

    operations = [
        migrations.CreateModel(
            name="QrPagoWompi",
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
                    "referencia",
                    models.CharField(
                        db_index=True,
                        max_length=64,
                        unique=True,
                        verbose_name="referencia Wompi",
                    ),
                ),
                (
                    "mesa_id",
                    models.PositiveIntegerField(db_index=True, verbose_name="mesa id"),
                ),
                (
                    "token",
                    models.CharField(
                        db_index=True,
                        help_text="Token público usado al iniciar el checkout (liga mesa/sesión).",
                        max_length=64,
                        verbose_name="token QR de mesa",
                    ),
                ),
                (
                    "amount_in_cents",
                    models.PositiveBigIntegerField(verbose_name="monto en centavos"),
                ),
                (
                    "currency",
                    models.CharField(default="COP", max_length=3, verbose_name="moneda"),
                ),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("PENDIENTE", "Pendiente"),
                            ("APROBADO", "Aprobado"),
                            ("RECHAZADO", "Rechazado"),
                            ("ERROR", "Error"),
                            ("CANCELADO", "Cancelado"),
                        ],
                        db_index=True,
                        default="PENDIENTE",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "wompi_transaction_id",
                    models.CharField(
                        blank=True,
                        db_index=True,
                        default="",
                        max_length=64,
                        verbose_name="id transacción Wompi",
                    ),
                ),
                (
                    "status_message",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=500,
                        verbose_name="mensaje de estado",
                    ),
                ),
                (
                    "datos_evento",
                    models.JSONField(
                        blank=True,
                        null=True,
                        verbose_name="último evento / consulta",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "aprobado_en",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="aprobado en"
                    ),
                ),
                (
                    "documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="pagos_qr_wompi",
                        to="inventory.documento",
                        verbose_name="documento",
                    ),
                ),
            ],
            options={
                "verbose_name": "pago QR Wompi",
                "verbose_name_plural": "pagos QR Wompi",
                "db_table": "pos_qr_pago_wompi",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="qrpagowompi",
            index=models.Index(
                fields=["documento", "estado"],
                name="pos_qr_pago_documen_idx",
            ),
        ),
    ]
